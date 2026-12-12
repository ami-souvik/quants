"""
Purpose: Step 1 — fill queued orders at today's open + 3 bps slippage, or expire on gap/no-data.
Reads: pending_orders (QUEUED), daily OHLCV bar for trade_date.
Writes: pending_orders (FILLED/EXPIRED), trades (ENTRY), positions (open).
Emits: FILL_BUY, ORDER_EXPIRED.
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from trader.alerts.slack import AlertEvent
from trader.ledger.paper_trade import PaperTradingLedger, SimulatedFill

logger = logging.getLogger(__name__)


@dataclass
class SettleOrdersResult:
    fills: list[SimulatedFill] = field(default_factory=list)
    expired_symbols: list[str] = field(default_factory=list)
    alerts: list[AlertEvent] = field(default_factory=list)


def settle_queued_orders(
    *,
    trade_date: str,
    ledger: PaperTradingLedger,
    queued_orders: list[dict[str, Any]],
    max_open_positions: int,
    db: Any,
    fetch_bars_fn: Callable[[str], list[dict[str, Any]]],
) -> SettleOrdersResult:
    """
    Settle QUEUED pending_orders created strictly before `trade_date`.
    Uses guarded transition (WHERE status='QUEUED') so reruns never double-fill.
    """
    res = SettleOrdersResult()
    trade_dt = date.fromisoformat(trade_date)

    for order in queued_orders:
        created_date = str(order.get("created_date", ""))[:10]
        if created_date and created_date >= trade_date:
            continue  # Never fill an order on the same day it was created

        sym = str(order.get("symbol", "")).upper()
        bars = fetch_bars_fn(sym)
        today_bars = [b for b in bars if str(b.get("date", ""))[:10] == trade_date]

        if not today_bars:
            # Leave QUEUED one extra day; expire if older than 1 calendar/trading gap (>2 days)
            try:
                age_days = (trade_dt - date.fromisoformat(created_date)).days if created_date else 0
            except ValueError:
                age_days = 0
            if age_days >= 2:
                reason = "EXPIRED · no data"
                if order.get("id") is not None:
                    db.update_pending_order_status(order["id"], "EXPIRED", expiry_reason=reason)
                res.expired_symbols.append(sym)
                res.alerts.append(AlertEvent(
                    kind="ORDER_EXPIRED",
                    severity="INFO",
                    run_date=trade_date,
                    symbol=sym,
                    payload={"reason": reason},
                ))
            continue

        open_price = float(today_bars[-1]["open"])
        fill, exp_reason = ledger.fill_pending_order(
            order,
            open_price=open_price,
            trade_date=trade_date,
            max_positions=max_open_positions,
        )

        if fill is not None:
            if order.get("id") is not None:
                updated = db.update_pending_order_status(
                    order["id"], "FILLED", filled_date=trade_date, filled_price=fill.fill_price
                )
                if updated is None:
                    logger.warning("[step1] Order %s already transitioned — skipping duplicate", order["id"])
                    continue
            db.put_trade({**fill.as_dict(), "price": fill.fill_price, "cost_inr": fill.total_cost_inr})
            res.fills.append(fill)
            res.alerts.append(AlertEvent(
                kind="FILL_BUY",
                severity="ACTION",
                run_date=trade_date,
                symbol=sym,
                payload={
                    "qty": fill.qty,
                    "fill_price": fill.fill_price,
                    "entry_low": order.get("entry_low", 0),
                    "entry_high": order.get("entry_high", 0),
                    "stop": order.get("stop", 0),
                    "target1": order.get("target1", 0),
                    "score": order.get("score", 0),
                    "thesis": order.get("thesis_summary", ""),
                },
            ))
        else:
            if order.get("id") is not None:
                db.update_pending_order_status(order["id"], "EXPIRED", expiry_reason=exp_reason)
            res.expired_symbols.append(sym)
            res.alerts.append(AlertEvent(
                kind="ORDER_EXPIRED",
                severity="INFO",
                run_date=trade_date,
                symbol=sym,
                payload={"reason": exp_reason or "gap rule"},
            ))

    return res
