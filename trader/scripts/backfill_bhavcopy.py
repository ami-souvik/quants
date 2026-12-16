"""
One-time backfill CLI to populate `bhavcopy_bars` with ~300 trading days
from `nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv`.

Usage:
    .venv/bin/python -m trader.scripts.backfill_bhavcopy --days 300 --sleep 1.2
"""
from __future__ import annotations

import argparse
import logging
from datetime import date

from trader.ingestion.bhavcopy import sync_bhavcopy_history
from trader.logging_config import setup_logging

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill NSE Bhavcopy history into Postgres.")
    parser.add_argument("--date", default=date.today().isoformat(), help="End date YYYY-MM-DD (default today)")
    parser.add_argument("--days", type=int, default=300, help="Trading days to backfill (default 300)")
    parser.add_argument("--sleep", type=float, default=1.2, help="Sleep seconds between archive requests")
    args = parser.parse_args()

    setup_logging()
    logger.info("Starting Bhavcopy backfill ending %s (%d trading days, sleep=%.2fs)", args.date, args.days, args.sleep)
    res = sync_bhavcopy_history(
        args.date,
        lookback_trading_days=args.days,
        backfill_sleep_seconds=args.sleep,
    )
    logger.info(
        "Backfill done: ready=%s backfilled=%d days coverage=%d/%d blocked=%s reason=%s",
        res.ready,
        len(res.backfilled_dates),
        res.universe_coverage,
        res.universe_total,
        res.blocked,
        res.stale_reason or "ok",
    )
    return 0 if (res.ready or res.backfilled_dates) else 1


if __name__ == "__main__":
    raise SystemExit(main())
