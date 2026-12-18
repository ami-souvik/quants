"""
NSE trading-holiday calendar and corporate event window checks (WS4 / G10).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

logger = logging.getLogger(__name__)

# NSE fixed equity holidays (2025-2026) — extendable via env/CSV
NSE_HOLIDAYS: frozenset[str] = frozenset({
    # 2025
    "2025-02-26", "2025-03-14", "2025-03-31", "2025-04-10", "2025-04-14",
    "2025-04-18", "2025-05-01", "2025-08-15", "2025-08-27", "2025-10-02",
    "2025-10-21", "2025-10-22", "2025-11-05", "2025-12-25",
    # 2026
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-08-15",
    "2026-09-14", "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24",
    "2026-12-25",
})


def is_nse_holiday(d: date | str) -> bool:
    """Return True if the date is a weekend or known NSE trading holiday."""
    dt = date.fromisoformat(d) if isinstance(d, str) else d
    if dt.weekday() >= 5:  # Saturday=5, Sunday=6
        return True
    return dt.isoformat() in NSE_HOLIDAYS


def prev_trading_day(d: date | str) -> date:
    """Return the most recent NSE trading day strictly before `d`."""
    dt = date.fromisoformat(d) if isinstance(d, str) else d
    cur = dt - timedelta(days=1)
    while is_nse_holiday(cur):
        cur -= timedelta(days=1)
    return cur


@dataclass
class EventCheckResult:
    calendar_readable: bool
    has_upcoming_event: bool
    event_detail: str = ""
    events_found: list[dict[str, str]] = field(default_factory=list)
    source: str = ""
    error: str = ""


def check_corporate_events(
    symbol: str,
    start_date: date | str,
    window_trading_days: int,
    calendar_source: dict[str, list[dict]] | None = None,
) -> EventCheckResult:
    """
    Check if `symbol` has a results date, ex-date, or board meeting inside
    [start_date, start_date + window_trading_days + 2].

    If `calendar_source` is None, attempts to read yfinance ticker.calendar.
    If reading fails, returns calendar_readable=False so G10 fails closed.
    """
    start_dt = date.fromisoformat(start_date) if isinstance(start_date, str) else start_date
    # Approximate calendar days for trading days + 2 buffer
    end_dt = start_dt + timedelta(days=int(window_trading_days * 1.5) + 3)

    if calendar_source is not None:
        events = calendar_source.get(symbol.upper(), [])
        events_found: list[dict[str, str]] = []
        first_match_detail = ""
        for ev in events:
            ev_date_str = str(ev.get("date", ""))
            if not ev_date_str:
                continue
            try:
                ev_dt = date.fromisoformat(ev_date_str[:10])
            except ValueError:
                continue
            ev_type = str(ev.get("type", "Event"))
            events_found.append({"type": ev_type, "date": ev_dt.isoformat()})
            if start_dt <= ev_dt <= end_dt and not first_match_detail:
                first_match_detail = f"{ev_type} on {ev_dt.isoformat()}"
        if first_match_detail:
            return EventCheckResult(
                calendar_readable=True,
                has_upcoming_event=True,
                event_detail=first_match_detail,
                events_found=events_found,
                source="calendar_source",
            )
        return EventCheckResult(
            calendar_readable=True,
            has_upcoming_event=False,
            events_found=events_found,
            source="calendar_source",
        )

    # Live yfinance calendar lookup
    try:
        import yfinance as yf

        ticker_obj = yf.Ticker(f"{symbol.upper()}.NS")
        cal = ticker_obj.calendar
        if cal is None:
            return EventCheckResult(
                calendar_readable=False,
                has_upcoming_event=False,
                event_detail="Calendar unavailable",
                source="yfinance",
                error="Calendar unavailable",
            )

        # yfinance returns a dict or DataFrame depending on version
        dates_to_check: list[tuple[str, date]] = []
        if isinstance(cal, dict):
            for key in ("Earnings Date", "Ex-Dividend Date", "Dividend Date"):
                val = cal.get(key)
                if isinstance(val, list):
                    for item in val:
                        if hasattr(item, "date"):
                            dates_to_check.append((key, item.date()))
                        elif isinstance(item, date):
                            dates_to_check.append((key, item))
                elif hasattr(val, "date"):
                    dates_to_check.append((key, val.date()))
                elif isinstance(val, date):
                    dates_to_check.append((key, val))

        events_found = [{"type": label, "date": ev_dt.isoformat()} for label, ev_dt in dates_to_check]
        for label, ev_dt in dates_to_check:
            if start_dt <= ev_dt <= end_dt:
                return EventCheckResult(
                    calendar_readable=True,
                    has_upcoming_event=True,
                    event_detail=f"{label} on {ev_dt.isoformat()}",
                    events_found=events_found,
                    source="yfinance",
                )
        return EventCheckResult(
            calendar_readable=True,
            has_upcoming_event=False,
            events_found=events_found,
            source="yfinance",
        )
    except Exception as exc:
        logger.warning("[calendar] Failed to read calendar for %s: %s", symbol, exc)
        return EventCheckResult(
            calendar_readable=False,
            has_upcoming_event=False,
            event_detail=f"Calendar fetch error: {exc}",
            source="yfinance",
            error=str(exc),
        )
