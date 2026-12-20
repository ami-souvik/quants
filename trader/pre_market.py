"""
Pre-market digest entry point (08:30 IST Mon–Fri).

Sends the Slack digest with today's queued orders and watchlist.
Makes no new trading decisions. Skips NSE holidays.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from trader.alerts.slack import AlertEvent, send
from trader.config.settings import get_settings
from trader.orchestration.runtime import get_runtime
from trader.storage import postgres

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def main() -> int:
    raw = os.environ.get("PAPER_TRADING_MODE", "true").lower()
    if raw not in ("1", "true", "yes"):
        logger.critical("PAPER_TRADING_MODE must be true. Aborting.")
        return 1

    settings = get_settings()
    runtime = get_runtime(settings)
    run_date = os.environ.get("TRADE_DATE") or settings.trade_date or datetime.now(IST).date().isoformat()
    if runtime.is_holiday(run_date):
        logger.info("NSE holiday (%s) — skipping pre-market digest.", run_date)
        return 0

    try:
        with postgres.advisory_lock("pre_market") as acquired:
            if not acquired:
                logger.info("Another pre_market run holds the advisory lock — exiting cleanly.")
                return 0
            queued = postgres.get_pending_orders(status="QUEUED")
            watchlist = postgres.get_watchlist()
    except Exception as exc:
        logger.warning("Pre-market digest DB read failed: %s", exc)
        send(
            AlertEvent(
                kind="RUN_FAILED",
                severity="URGENT",
                run_date=run_date,
                payload={"job": "pre_market", "error": str(exc)},
            ),
            is_holiday_fn=runtime.is_holiday,
        )
        return 1

    queued_syms = ", ".join(f"{o['symbol']}({o['qty']})" for o in queued) or "none"
    skipped = [w for w in watchlist if w.get("status") == "SKIPPED"]
    summary = f"Queued: {queued_syms} | Skipped: {len(skipped)}"

    send(
        AlertEvent(
            kind="DIGEST_PRE_MARKET",
            severity="INFO",
            run_date=run_date,
            payload={
                "queued_count": len(queued),
                "watchlist_count": len(watchlist),
                "summary": summary,
            },
        ),
        is_holiday_fn=runtime.is_holiday,
    )
    logger.info("Pre-market digest completed for %s.", run_date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
