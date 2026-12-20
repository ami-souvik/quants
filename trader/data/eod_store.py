"""
Full EQ-series Bhavcopy store (`eod_bars`) and corporate-action back-adjustment.

Separate from the Nifty-500 `bhavcopy_bars` table so existing execution/legacy
flows remain untouched while the deterministic screen operates over all EQ stocks.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from trader.config.screen import CORPORATE_ACTION_THRESHOLD, ScreenConfig
from trader.discovery.calendar import is_nse_holiday
from trader.ingestion.bhavcopy import (
    parse_bhavcopy_csv,
    parse_mto_delivery,
    parse_udiff_bhavcopy_zip,
)
from trader.nse import BhavcopyBlockedError, NSEClient, get_nse_client

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CorporateActionEvent:
    symbol: str
    date: str
    factor: float
    stored_prev_close: float
    bhavcopy_prev_close: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "date": self.date,
            "factor": self.factor,
            "stored_prev_close": self.stored_prev_close,
            "bhavcopy_prev_close": self.bhavcopy_prev_close,
        }


@dataclass
class EodSyncResult:
    trade_date: str
    ingested_dates: list[str] = field(default_factory=list)
    skipped_existing_dates: list[str] = field(default_factory=list)
    missing_dates: list[str] = field(default_factory=list)
    corporate_actions: list[CorporateActionEvent] = field(default_factory=list)
    table_size_mb: float = 0.0
    table_size_alert: bool = False
    blocked: bool = False
    target_ready: bool = False


def _bhav_rows_to_eod_rows(parsed_rows: list[dict[str, Any]], trade_date: date) -> list[dict[str, Any]]:
    """Keep only EQ-series rows and map to `eod_bars` schema."""
    date_iso = trade_date.isoformat()
    out: list[dict[str, Any]] = []
    for r in parsed_rows:
        if str(r.get("series", "")).upper() != "EQ":
            continue
        vol = int(r.get("volume", 0) or 0)
        close_p = float(r["close"])
        turnover_lacs = r.get("turnover_lacs")
        if turnover_lacs is not None:
            traded_value = round(float(turnover_lacs) * 1e5, 4)
        else:
            traded_value = round(close_p * vol, 4)
        out.append({
            "symbol": str(r["symbol"]).upper(),
            "date": date_iso,
            "series": "EQ",
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": close_p,
            "prev_close": float(r["prev_close"]) if r.get("prev_close") is not None else None,
            "volume": vol,
            "traded_value": traded_value,
            "delivery_pct": float(r["deliv_pct"]) if r.get("deliv_pct") is not None else None,
            "isin": str(r.get("isin") or "").upper() or None,
        })
    return out


def parse_full_eq_bhavcopy_csv(raw_bytes: bytes, trade_date: date) -> list[dict[str, Any]]:
    """Parse ALL EQ-series stocks from NSE `sec_bhavdata_full_{ddmmyyyy}.csv`."""
    parsed, _ = parse_bhavcopy_csv(raw_bytes, trade_date, universe_symbols=set(), keep_symbols=None)
    return _bhav_rows_to_eod_rows(parsed, trade_date)


def parse_full_eq_udiff_zip(
    zip_bytes: bytes,
    trade_date: date,
    *,
    delivery_map: dict[tuple[str, str], tuple[int | None, float | None]] | None = None,
) -> list[dict[str, Any]]:
    """Parse ALL EQ-series stocks from NSE UDiFF Common Bhavcopy ZIP."""
    parsed, _ = parse_udiff_bhavcopy_zip(
        zip_bytes,
        trade_date,
        delivery_map=delivery_map,
        universe_symbols=set(),
        keep_symbols=None,
    )
    return _bhav_rows_to_eod_rows(parsed, trade_date)


def detect_corporate_actions(
    stored_prev_closes: dict[str, float],
    incoming_rows: list[dict[str, Any]],
    trade_date: str,
    *,
    diff_threshold: float = CORPORATE_ACTION_THRESHOLD,
) -> list[CorporateActionEvent]:
    """
    Detect split/bonus corporate actions by comparing each symbol's stored previous
    close against today's Bhavcopy `prev_close`.

    When |bhavcopy_prev_close - stored_prev_close| / stored_prev_close > diff_threshold (default 3%),
    records factor = bhavcopy_prev_close / stored_prev_close.
    """
    events: list[CorporateActionEvent] = []
    for row in incoming_rows:
        sym = str(row["symbol"]).upper()
        stored_pc = stored_prev_closes.get(sym)
        bhav_pc = row.get("prev_close")
        if stored_pc is None or bhav_pc is None:
            continue
        stored_pc_f = float(stored_pc)
        bhav_pc_f = float(bhav_pc)
        if stored_pc_f <= 0 or bhav_pc_f <= 0:
            continue
        rel_diff = abs(bhav_pc_f - stored_pc_f) / stored_pc_f
        if rel_diff > diff_threshold:
            factor = round(bhav_pc_f / stored_pc_f, 6)
            events.append(CorporateActionEvent(
                symbol=sym,
                date=trade_date,
                factor=factor,
                stored_prev_close=round(stored_pc_f, 4),
                bhavcopy_prev_close=round(bhav_pc_f, 4),
            ))
    return events


def apply_corporate_action_to_bars(
    bars: list[dict[str, Any]],
    symbol: str,
    ex_date: str,
    factor: float,
) -> list[dict[str, Any]]:
    """
    Pure helper (mirrors Postgres `back_adjust_eod_bars`): back-adjust stored prices
    for `symbol` strictly before `ex_date` by `factor`, and volume by `1 / factor`.
    Returns a new list of dicts without mutating input dicts.
    """
    sym_u = symbol.upper()
    out: list[dict[str, Any]] = []
    for b in bars:
        row = dict(b)
        if str(row["symbol"]).upper() == sym_u and str(row["date"])[:10] < ex_date and factor > 0:
            for col in ("open", "high", "low", "close"):
                row[col] = round(float(row[col]) * factor, 4)
            if row.get("prev_close") is not None:
                row["prev_close"] = round(float(row["prev_close"]) * factor, 4)
            row["volume"] = int(round(float(row.get("volume", 0) or 0) / factor))
        out.append(row)
    return out


def fetch_full_eq_day(
    target_dt: date,
    *,
    client: NSEClient,
    shared_http: Any = None,
) -> list[dict[str, Any]]:
    """
    Fetch all EQ-series rows for `target_dt` from NSE archives:
    primary `sec_bhavdata_full_{ddmmyyyy}.csv`, fallback UDiFF ZIP + MTO delivery.
    Returns empty list on 404/holiday.
    """
    kw = {"client": shared_http} if shared_http is not None else {}

    fetched_full = client.fetch_bhavcopy_csv(target_dt, **kw)
    if fetched_full is not None:
        raw_bytes, _sha = fetched_full
        rows = parse_full_eq_bhavcopy_csv(raw_bytes, target_dt)
        if rows:
            return rows

    fetch_udiff = getattr(client, "fetch_udiff_bhavcopy_zip", None)
    if callable(fetch_udiff):
        fetched_zip = fetch_udiff(target_dt, **kw)
        if isinstance(fetched_zip, tuple) and len(fetched_zip) == 2:
            zip_bytes, _sha = fetched_zip
            deliv_map: dict[tuple[str, str], tuple[int | None, float | None]] = {}
            fetch_mto = getattr(client, "fetch_mto_delivery_dat", None)
            if callable(fetch_mto):
                try:
                    mto_res = fetch_mto(target_dt, **kw)
                    if isinstance(mto_res, tuple) and len(mto_res) == 2:
                        deliv_map = parse_mto_delivery(mto_res[0])
                except Exception as exc:
                    logger.debug("[eod_store] MTO fetch failed for %s: %s", target_dt, exc)
            rows = parse_full_eq_udiff_zip(zip_bytes, target_dt, delivery_map=deliv_map)
            if rows:
                return rows

    return []


def ingest_eod_day(
    trade_date: str,
    rows: list[dict[str, Any]],
    *,
    db: Any,
    config: ScreenConfig | None = None,
) -> list[CorporateActionEvent]:
    """
    Detect corporate actions against stored prior closes, persist events, back-adjust
    prior stored bars, and upsert today's EQ rows into `eod_bars`.
    """
    cfg = config or ScreenConfig()
    if not rows:
        return []

    stored_prev = db.get_eod_prev_closes(trade_date)
    ca_events = detect_corporate_actions(
        stored_prev,
        rows,
        trade_date,
        diff_threshold=cfg.corporate_action_diff_threshold,
    )
    if ca_events:
        db.insert_corporate_action_events([ev.as_dict() for ev in ca_events])
        for ev in ca_events:
            db.back_adjust_eod_bars(ev.symbol, ev.date, ev.factor)
            logger.info(
                "[eod_store] Corporate action %s on %s: factor=%.4f (stored=%.2f vs prev_close=%.2f)",
                ev.symbol, ev.date, ev.factor, ev.stored_prev_close, ev.bhavcopy_prev_close,
            )

    db.upsert_eod_bars(rows)
    return ca_events


def check_eod_table_size(
    *,
    db: Any,
    alert_mb: float = 300.0,
) -> tuple[float, bool]:
    """Check `eod_bars` relation size in MB and warn if exceeding `alert_mb`."""
    try:
        sz_bytes = db.get_eod_table_size_bytes()
    except Exception as exc:
        logger.debug("[eod_store] Could not check eod_bars table size: %s", exc)
        return 0.0, False
    sz_mb = round(sz_bytes / (1024.0 * 1024.0), 2)
    is_over = sz_mb > alert_mb
    if is_over:
        logger.warning(
            "[eod_store] ALERT: eod_bars table size %.2f MB exceeds threshold %.0f MB",
            sz_mb, alert_mb,
        )
    return sz_mb, is_over


def candidate_trading_dates_for_gap_fill(
    trade_date: str,
    existing_dates: set[str],
    *,
    max_gap_sessions: int = 5,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
) -> list[date]:
    """
    Build chronological list of dates to fetch for daily sync: up to `max_gap_sessions`
    missed trading sessions strictly before `trade_date`, plus `trade_date` itself if missing.
    """
    target_dt = date.fromisoformat(trade_date)
    prior_missing: list[date] = []
    cur = target_dt - timedelta(days=1)
    checked = 0
    while checked < max_gap_sessions * 2 + 5 and len(prior_missing) < max_gap_sessions:
        ds = cur.isoformat()
        if not is_holiday_fn(ds):
            checked += 1
            if ds not in existing_dates:
                prior_missing.append(cur)
            else:
                # Stop once we hit an already-ingested recent session
                break
        cur -= timedelta(days=1)

    dates_asc = list(reversed(prior_missing))
    if trade_date not in existing_dates:
        dates_asc.append(target_dt)
    return dates_asc


def sync_eod_daily(
    trade_date: str,
    *,
    db: Any = None,
    nse_client: NSEClient | None = None,
    config: ScreenConfig | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
    sleep_seconds: float = 0.5,
) -> EodSyncResult:
    """
    Daily job sync: fetch `trade_date`'s full EQ Bhavcopy, fill any gap of up to
    `config.daily_gap_fill_sessions` (default 5) missed sessions, apply corporate-action
    back-adjustment, and check `eod_bars` table size.
    """
    if db is None:
        from trader.storage import postgres as db
    cfg = config or ScreenConfig()
    client = nse_client or get_nse_client()
    res = EodSyncResult(trade_date=trade_date)

    existing = set(db.get_eod_distinct_dates(up_to_date=trade_date, limit=30))
    to_fetch = candidate_trading_dates_for_gap_fill(
        trade_date,
        existing,
        max_gap_sessions=cfg.daily_gap_fill_sessions,
        is_holiday_fn=is_holiday_fn,
    )
    if trade_date in existing:
        res.target_ready = True
        res.skipped_existing_dates.append(trade_date)

    new_http = getattr(client, "_new_client", None)
    shared_http = new_http() if callable(new_http) else None
    try:
        for idx, dt in enumerate(to_fetch):
            ds = dt.isoformat()
            try:
                rows = fetch_full_eq_day(dt, client=client, shared_http=shared_http)
            except BhavcopyBlockedError as exc:
                logger.warning("[eod_store] Blocked fetching %s: %s", ds, exc)
                res.blocked = True
                res.missing_dates.append(ds)
                break
            except Exception as exc:
                logger.warning("[eod_store] Error fetching %s: %s", ds, exc)
                res.missing_dates.append(ds)
                continue

            if not rows:
                res.missing_dates.append(ds)
                continue

            ca_evs = ingest_eod_day(ds, rows, db=db, config=cfg)
            res.ingested_dates.append(ds)
            res.corporate_actions.extend(ca_evs)
            if ds == trade_date:
                res.target_ready = True

            if sleep_seconds > 0 and idx < len(to_fetch) - 1:
                time.sleep(sleep_seconds)
    finally:
        if shared_http is not None:
            shared_http.close()

    sz_mb, is_over = check_eod_table_size(db=db, alert_mb=cfg.eod_table_size_alert_mb)
    res.table_size_mb = sz_mb
    res.table_size_alert = is_over
    return res
