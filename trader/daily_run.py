"""
GitHub Actions entry point for the post-close paper-trading run.

Triggered by GitHub Actions at 18:15 IST Mon–Fri (12:45 UTC, `45 12 * * 1-5`).

CRITICAL SAFETY GATES (checked before anything else):
1. PAPER_TRADING_MODE must be True — exits hard if false.
2. Kite order-placement methods are NEVER imported or called.
3. Daily run is idempotent — running twice on the same day is safe.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

# setup_logging must run before any other trader imports so all loggers inherit
# the handlers (file + console) from the root logger.
from trader.logging_config import setup_logging

IST = ZoneInfo("Asia/Kolkata")

# Write to a datetime-stamped log file so every run gets its own isolated file.
# e.g. logs/trader-2026-06-13T17-05-32.log
# Using datetime (not date) ensures a second run on the same day never appends
# to a previous run's file — each upload to S3 contains exactly one run's lines.
# Falls back to LOG_FILE env var only when explicitly set (local/API usage).
_run_datetime = datetime.now(IST).strftime("%Y-%m-%dT%H-%M-%S")
_default_log_file = f"logs/trader-{_run_datetime}.log"
_log_file = os.environ.get("LOG_FILE") or _default_log_file
setup_logging(log_file=_log_file)
logger = logging.getLogger(__name__)


# ── Phase 1 safety gate ────────────────────────────────────────────────────────

def _enforce_paper_trading_mode() -> None:
    """
    CRITICAL: Abort immediately if PAPER_TRADING_MODE is not True.
    This gate must be the first thing that runs — before any imports that could
    trigger broker connectivity.
    """
    raw = os.environ.get("PAPER_TRADING_MODE", "true").lower()
    if raw not in ("1", "true", "yes"):
        msg = (
            "PAPER_TRADING_MODE is not set to True. "
            "Phase 1 only runs in paper mode. Set PAPER_TRADING_MODE=true and restart."
        )
        logger.critical(msg)
        sys.exit(1)


def _check_dry_run() -> bool:
    raw = os.environ.get("DRY_RUN", "false").lower()
    return raw in ("1", "true", "yes")


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> int:
    _enforce_paper_trading_mode()
    dry_run = _check_dry_run()

    if dry_run:
        logger.info("DRY_RUN mode: DynamoDB writes and fills are no-ops.")

    # Override settings for dry-run before loading anything else
    if dry_run:
        os.environ["DRY_RUN"] = "true"

    # Import after gate check so no broker module has a chance to initialise
    from trader.config.settings import get_settings
    from trader.orchestration.runner import run_daily
    from trader.storage import postgres

    trade_date = os.environ.get("TRADE_DATE") or get_settings().trade_date or None  # allow override for backfill runs
    if trade_date:
        logger.info("TRADE_DATE override: %s", trade_date)
    else:
        trade_date = datetime.now(IST).date().isoformat()

    run_started_at = datetime.now(IST).isoformat()
    logger.info("Paper trading run starting for %s (dry_run=%s)", trade_date, dry_run)

    try:
        with postgres.advisory_lock("daily_run") as acquired:
            if not acquired:
                logger.info("Another daily_run holds the advisory lock — exiting cleanly.")
                return 0
            run_state = run_daily(trade_date)
    except KeyboardInterrupt:
        logger.info("Run interrupted by user.")
        _save_log_session(_log_file, run_started_at, trade_date)
        return 0
    except Exception as e:
        logger.exception("Daily run failed with unhandled exception: %s", e)
        try:
            from trader.alerts.slack import AlertEvent, send
            send(AlertEvent(
                kind="RUN_FAILED",
                severity="URGENT",
                run_date=trade_date,
                payload={"job": "daily_run", "error": str(e)[:300]},
            ))
        except Exception:
            pass
        _save_log_session(_log_file, run_started_at, trade_date)
        return 1

    completed = run_state.get("completed_at")
    cost = run_state.get("total_cost_usd", 0.0)
    logger.info("Run finished at %s | total LLM cost today: $%.4f", completed, cost)

    if cost > 1.00:
        logger.warning("Daily LLM cost $%.4f exceeds $1.00 budget — review model usage.", cost)

    # Persist the completed log session to PostgreSQL
    _save_log_session(_log_file, run_started_at, trade_date)

    return 0


def _save_log_session(log_file: str, run_started_at: str, trade_date: str) -> None:
    """Save the local log file to PostgreSQL daily_logs. Non-fatal — logs errors but never raises."""
    try:
        if not os.path.exists(log_file):
            return

        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            raw_lines = f.readlines()

        lines = []
        error_count = 0
        warning_count = 0

        for line in raw_lines:
            line_str = line.strip()
            if not line_str:
                continue
            level = "INFO"
            if "ERROR" in line_str or "CRITICAL" in line_str:
                level = "ERROR"
                error_count += 1
            elif "WARNING" in line_str:
                level = "WARNING"
                warning_count += 1
            elif "DEBUG" in line_str:
                level = "DEBUG"

            lines.append({
                "timestamp": run_started_at,
                "level": level,
                "logger": "trader",
                "message": line_str,
                "raw": line_str,
            })

        from trader.storage import postgres
        postgres.save_daily_log(
            run_datetime=run_started_at,
            date_str=trade_date,
            lines=lines,
            error_count=error_count,
            warning_count=warning_count,
        )
        logger.info("Daily run log session persisted to PostgreSQL.")
    except Exception as exc:
        logger.error("Log PostgreSQL persistence failed: %s", exc)


if __name__ == "__main__":
    sys.exit(main())

