"""
Purpose: Step 2 — check open positions for stop-loss, target, time, or restriction exits.
Reads: open positions in ledger, daily OHLCV bars since entry.
Writes: positions (closed), trades (EXIT).
Emits: STOP_HIT, TARGET_HIT, TIME_EXIT.
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md, docs/04-autopilot-gate.md
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from trader.alerts.slack import AlertEvent
from trader.ledger.exits import evaluate_exit_bars, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger, SimulatedFill

logger = logging.getLogger(__name__)


@dataclass
class ExitsStepResult:
    exits: list[SimulatedFill] = field(default_factory=list)
    stopped_out_dates: dict[str, str] = field(default_factory=dict)
    alerts: list[AlertEvent] = field(default_factory=list)


def run_exits_step(
    *,
    trade_date: str,
    ledger: PaperTradingLedger,
    db: Any,
    fetch_bars_fn: Callable[[str], list[dict[str, Any]]],
    is_restricted_fn: Callable[[str], bool] | None = None,
) -> ExitsStepResult:
    """
    Evaluate deterministic exit rules on every open position (including positions
    filled in Step 1). Updates closed positions and persists exit trades.
    """
    res = ExitsStepResult()

    for sym, pos in list(ledger.positions.items()):
        if pos.qty <= 0:
            continue

        bars = fetch_bars_fn(sym)
        if not bars:
            continue

        pos.current_price = float(bars[-1]["close"])
        restricted = bool(is_restricted_fn(sym)) if is_restricted_fn else False
        trig = evaluate_exit_bars(pos, bars, is_restricted=restricted)
        if trig is None:
            continue

        exit_fill = execute_exit(ledger, pos, trig)
        if exit_fill is None:
            continue

        db.put_trade({**exit_fill.as_dict(), "price": exit_fill.fill_price, "cost_inr": exit_fill.total_cost_inr})
        db.put_position({
            "ticker": pos.ticker,
            "qty": 0,
            "avg_price": pos.avg_price,
            "days_held": pos.days_held,
            "current_price": exit_fill.fill_price,
            "stop_loss_price": pos.stop_loss_price,
            "target_price": pos.target_price,
            "kill_conditions": pos.kill_conditions,
            "entry_date": pos.entry_date,
            "horizon_days": pos.horizon_days,
            "sector": pos.sector,
            "is_closed": True,
            "status": trig.reason,
            "exit_reason": trig.reason,
            "entry_fill_date": pos.entry_fill_date,
            "exit_date": trig.exit_date,
            "exit_price": exit_fill.fill_price,
            "realised_pnl_inr": pos.realised_pnl_inr,
            "r_multiple": pos.r_multiple,
            "entry_cost_inr": pos.entry_cost_inr,
        })
        # Remove closed position from in-memory dict so a later re-entry starts clean
        ledger.positions.pop(sym, None)

        if trig.reason == "STOP_HIT":
            res.stopped_out_dates[sym] = trig.exit_date

        res.exits.append(exit_fill)
        kind = trig.reason if trig.reason in ("STOP_HIT", "TARGET_HIT", "TIME_EXIT") else "TIME_EXIT"
        res.alerts.append(AlertEvent(
            kind=kind,
            severity="ACTION",
            run_date=trade_date,
            symbol=sym,
            payload={
                "exit_price": exit_fill.fill_price,
                "realised_pnl_inr": pos.realised_pnl_inr or 0.0,
                "r_multiple": pos.r_multiple or 0.0,
                "days_held": pos.days_held,
                "gapped": trig.gapped,
            },
        ))

    return res
