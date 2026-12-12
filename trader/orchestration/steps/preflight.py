"""
Purpose: Step 0 preflight — paper gate, holiday check, idempotency, state load, freshness check.
Reads: profile, rule_overrides, lessons, nav_history, positions, pending_orders, reference OHLCV bar.
Writes: none (emits DATA_STALE alert if reference bar for trade_date is missing).
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from trader.alerts.slack import AlertEvent
from trader.config.rules import EffectiveRules, get_effective_rules
from trader.config.settings import Settings, get_settings
from trader.discovery.calendar import is_nse_holiday
from trader.ledger.paper_trade import PaperTradingLedger

logger = logging.getLogger(__name__)


@dataclass
class PreflightResult:
    should_run: bool
    skip_reason: str = ""          # "HOLIDAY" | "ALREADY_COMPLETED" | "STALE_DATA" | ""
    rules: EffectiveRules | None = None
    lessons_context: str = ""
    ledger: PaperTradingLedger | None = None
    queued_orders: list[dict[str, Any]] = field(default_factory=list)
    alerts: list[AlertEvent] = field(default_factory=list)


def run_preflight(
    *,
    trade_date: str,
    db: Any,
    load_ledger_fn: Callable[[str], PaperTradingLedger],
    fetch_ref_bars_fn: Callable[[str], list[dict[str, Any]]],
    settings: Settings | None = None,
) -> PreflightResult:
    """
    Execute Step 0 preflight checks for `trade_date`.
    If reference market data for `trade_date` is missing (and not IS_MOCK),
    returns should_run=False with skip_reason="STALE_DATA" and a DATA_STALE alert.
    """
    cfg = settings or get_settings()
    if not cfg.paper_trading_mode:
        raise RuntimeError("PAPER_TRADING_MODE must be True.")

    if not cfg.is_mock and is_nse_holiday(trade_date):
        logger.info("[step0] NSE holiday (%s) — skipping.", trade_date)
        return PreflightResult(should_run=False, skip_reason="HOLIDAY")

    if db.daily_run_already_completed(trade_date):
        logger.info("[step0] Daily run for %s already completed — skipping.", trade_date)
        return PreflightResult(should_run=False, skip_reason="ALREADY_COMPLETED")

    # Freshness check: verify reference bar for trade_date exists (unless mock)
    if not cfg.is_mock:
        ref_bars = fetch_ref_bars_fn(trade_date)
        has_today = any(str(b.get("date", ""))[:10] == trade_date for b in ref_bars)
        if not has_today:
            logger.error("[step0] Reference bar missing for %s — DATA_STALE.", trade_date)
            return PreflightResult(
                should_run=False,
                skip_reason="STALE_DATA",
                alerts=[
                    AlertEvent(
                        kind="DATA_STALE",
                        severity="URGENT",
                        run_date=trade_date,
                        payload={"feed": "yfinance", "age": f"missing {trade_date}"},
                    )
                ],
            )

    profile = None
    overrides: dict[str, str] = {}
    lessons_text = ""
    try:
        profile = db.get_profile()
        overrides = db.get_rule_overrides()
        lessons = db.get_lessons(limit=5)
        if lessons:
            lessons_text = "\n".join(
                f"- [{l.get('week_start', '')}] {l.get('text', '')}" for l in lessons
            )
    except Exception as exc:
        logger.debug("[step0] Profile/lessons lookup skipped: %s", exc)

    rules = get_effective_rules(profile=profile, overrides=overrides, settings=cfg)
    ledger = load_ledger_fn(trade_date)

    try:
        queued = db.get_pending_orders(status="QUEUED")
    except Exception as exc:
        logger.warning("[step0] Could not load pending_orders: %s", exc)
        queued = []

    return PreflightResult(
        should_run=True,
        rules=rules,
        lessons_context=lessons_text,
        ledger=ledger,
        queued_orders=queued,
    )
