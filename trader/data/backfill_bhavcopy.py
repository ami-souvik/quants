"""
Local CLI to backfill full EQ-series daily Bhavcopy files into Postgres `eod_bars`.

Throttled with retries, skips holidays and 404s, idempotent and resumable.
Ingests chronologically (oldest -> newest) so corporate-action detection compares
each session's `prev_close` against the stored prior close accurately.

Usage:
    .venv/bin/python -m trader.data.backfill_bhavcopy --sessions 520
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import date, timedelta
from typing import Any, Callable

from trader.config.screen import ScreenConfig
from trader.data.eod_store import (
    EodSyncResult,
    check_eod_table_size,
    fetch_full_eq_day,
    ingest_eod_day,
)
from trader.discovery.calendar import is_nse_holiday
from trader.logging_config import setup_logging
from trader.nse import BhavcopyBlockedError, NSEClient, get_nse_client

logger = logging.getLogger(__name__)


def plan_backfill_dates(
    end_date: str,
    sessions: int,
    existing_dates: set[str],
    *,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
) -> list[date]:
    """
    Walk backwards from `end_date` counting non-holiday trading weekdays until
    `sessions` trading dates are covered. Return only dates NOT yet in `existing_dates`,
    ordered chronologically (oldest first).
    """
    cur = date.fromisoformat(end_date)
    needed: list[date] = []
    counted = 0
    # Bound calendar scan generously for holidays/weekends
    max_cal_days = max(sessions * 2 + 60, 120)
    steps = 0
    while counted < sessions and steps < max_cal_days:
        ds = cur.isoformat()
        if not is_holiday_fn(ds):
            counted += 1
            if ds not in existing_dates:
                needed.append(cur)
        cur -= timedelta(days=1)
        steps += 1
    needed.reverse()
    return needed


def backfill_eod_bhavcopy(
    *,
    end_date: str,
    sessions: int = 520,
    sleep_seconds: float = 0.6,
    db: Any = None,
    nse_client: NSEClient | None = None,
    config: ScreenConfig | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
) -> EodSyncResult:
    """Idempotent, resumable, throttled backfill of `sessions` full-EQ Bhavcopy days."""
    if db is None:
        from trader.storage import postgres as db
    cfg = config or ScreenConfig()
    client = nse_client or get_nse_client()
    res = EodSyncResult(trade_date=end_date)

    existing = set(db.get_eod_distinct_dates(up_to_date=end_date, limit=sessions + 200))
    planned = plan_backfill_dates(end_date, sessions, existing, is_holiday_fn=is_holiday_fn)
    res.skipped_existing_dates = sorted(d for d in existing if d <= end_date)

    logger.info(
        "[backfill] Planned %d missing sessions out of %d ending %s (%d already in eod_bars)",
        len(planned), sessions, end_date, len(existing),
    )

    new_http = getattr(client, "_new_client", None)
    shared_http = new_http() if callable(new_http) else None
    try:
        for idx, dt in enumerate(planned, start=1):
            ds = dt.isoformat()
            try:
                rows = fetch_full_eq_day(dt, client=client, shared_http=shared_http)
            except BhavcopyBlockedError as exc:
                logger.warning("[backfill] Blocked on %s: %s — stopping (re-run to resume)", ds, exc)
                res.blocked = True
                res.missing_dates.append(ds)
                break
            except Exception as exc:
                logger.warning("[backfill] Failed on %s (skipping): %s", ds, exc)
                res.missing_dates.append(ds)
                continue

            if not rows:
                logger.debug("[backfill] 404/holiday skipped: %s", ds)
                res.missing_dates.append(ds)
            else:
                ca_evs = ingest_eod_day(ds, rows, db=db, config=cfg)
                res.ingested_dates.append(ds)
                res.corporate_actions.extend(ca_evs)
                if ds == end_date:
                    res.target_ready = True

            if idx % 20 == 0 or idx == len(planned):
                logger.info(
                    "[backfill] Progress %d/%d | ingested=%d skipped_404=%d ca=%d latest=%s",
                    idx, len(planned), len(res.ingested_dates),
                    len(res.missing_dates), len(res.corporate_actions), ds,
                )

            if sleep_seconds > 0 and idx < len(planned):
                time.sleep(sleep_seconds)
    finally:
        if shared_http is not None:
            shared_http.close()

    sz_mb, is_over = check_eod_table_size(db=db, alert_mb=cfg.eod_table_size_alert_mb)
    res.table_size_mb = sz_mb
    res.table_size_alert = is_over
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill full EQ-series NSE Bhavcopy into eod_bars.")
    parser.add_argument("--sessions", type=int, default=520, help="Number of trading sessions to cover (default 520)")
    parser.add_argument("--end-date", default=date.today().isoformat(), help="End date YYYY-MM-DD (default today)")
    parser.add_argument("--sleep", type=float, default=0.6, help="Seconds to pause between archive requests")
    args = parser.parse_args()

    setup_logging()
    res = backfill_eod_bhavcopy(
        end_date=args.end_date,
        sessions=args.sessions,
        sleep_seconds=args.sleep,
    )
    logger.info(
        "[backfill] Done: ingested=%d existing=%d missing=%d ca=%d size=%.2fMB alert=%s blocked=%s",
        len(res.ingested_dates),
        len(res.skipped_existing_dates),
        len(res.missing_dates),
        len(res.corporate_actions),
        res.table_size_mb,
        res.table_size_alert,
        res.blocked,
    )
    return 0 if not res.blocked else 1


if __name__ == "__main__":
    raise SystemExit(main())
