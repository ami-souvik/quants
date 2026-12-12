"""
Purpose: Step 3 — mark open holdings to market, compute NAV, check breakers & weekly loss brake.
Reads: ledger open positions, holding close prices, prior nav_history.
Writes: nav_history.
Emits: CIRCUIT_BREAKER, WEEKLY_LOSS_BRAKE.
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from trader.alerts.slack import AlertEvent
from trader.config.rules import EffectiveRules
from trader.ledger.paper_trade import NAVSnapshot, PaperTradingLedger

logger = logging.getLogger(__name__)


@dataclass
class MarkResult:
    nav_snapshot: NAVSnapshot
    weekly_return_pct: float = 0.0
    weekly_loss_brake_tripped: bool = False
    circuit_breaker_tripped: bool = False
    alerts: list[AlertEvent] = field(default_factory=list)


def _compute_weekly_return_pct(db: Any, trade_date: str, current_nav: float) -> float:
    """Compute return from Monday (or latest prior week close) to `current_nav`."""
    try:
        dt = date.fromisoformat(trade_date)
        monday = dt - timedelta(days=dt.weekday())
        history = db.get_nav_history()
        base_nav = None
        for row in history:
            r_date = str(row.get("date", ""))[:10]
            if r_date < monday.isoformat():
                base_nav = float(row.get("nav_inr", 0.0))
        if base_nav and base_nav > 0:
            return round(((current_nav - base_nav) / base_nav) * 100, 4)
    except Exception:
        pass
    return 0.0


def run_mark_step(
    *,
    trade_date: str,
    ledger: PaperTradingLedger,
    holding_prices: dict[str, float],
    rules: EffectiveRules,
    db: Any,
    nifty_close: float = 0.0,
    nifty_1d_pct: float = 0.0,
    daily_llm_cost_usd: float = 0.0,
    decisions_made: int = 0,
    decisions_skipped: int = 0,
    schema_error_count: int = 0,
    persist_nav: bool = True,
) -> MarkResult:
    """
    Mark open holdings to market, compute NAV, evaluate drawdown/weekly-loss brakes,
    and optionally persist the NAV snapshot.
    """
    prev_nav = None
    try:
        prev_date = (date.fromisoformat(trade_date) - timedelta(days=1)).isoformat()
        prev_item = db.get_nav(prev_date)
        if prev_item:
            prev_nav = float(prev_item.get("nav_inr", 0))
    except Exception:
        pass

    nav_snap = ledger.calculate_nav(current_prices=holding_prices, previous_nav_inr=prev_nav)
    alerts: list[AlertEvent] = []

    cb = ledger.check_circuit_breakers(
        ticker="PORTFOLIO",
        is_restricted=False,
        daily_llm_cost_usd=daily_llm_cost_usd,
    )
    if cb.drawdown_triggered or cb.sector_cap_triggered or cb.concentration_triggered:
        alerts.append(AlertEvent(
            kind="CIRCUIT_BREAKER",
            severity="URGENT",
            run_date=trade_date,
            payload={
                "breaker": ", ".join(cb.active_names()),
                "detail": f"Drawdown {nav_snap.drawdown_pct:.2f}% (limit {rules.circuit_breaker_drawdown * 100:.0f}%)",
            },
        ))

    weekly_ret = _compute_weekly_return_pct(db, trade_date, nav_snap.nav_inr)
    weekly_tripped = weekly_ret <= -(rules.weekly_loss_brake * 100.0)
    if weekly_tripped:
        alerts.append(AlertEvent(
            kind="WEEKLY_LOSS_BRAKE",
            severity="URGENT",
            run_date=trade_date,
            payload={"weekly_return_pct": weekly_ret},
        ))

    if persist_nav:
        db.put_nav({
            "date": trade_date,
            **nav_snap.as_dict(),
            "nifty50_close": nifty_close,
            "nifty50_daily_return_pct": nifty_1d_pct,
            "total_llm_cost_usd_today": daily_llm_cost_usd,
            "decisions_made": decisions_made,
            "decisions_skipped": decisions_skipped,
            "schema_error_count": schema_error_count,
        })

    return MarkResult(
        nav_snapshot=nav_snap,
        weekly_return_pct=weekly_ret,
        weekly_loss_brake_tripped=weekly_tripped,
        circuit_breaker_tripped=cb.blocks_new_buy,
        alerts=alerts,
    )
