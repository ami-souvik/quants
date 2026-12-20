"""
Deterministic exit engine for open paper-trading positions (WS1).

Checks each open position against daily OHLC bars (open, high, low, close)
in chronological order:
  1. Gap-down through stop: if open <= stop -> exit at open (gapped=True, STOP_HIT).
  2. Intraday stop hit:     else if low <= stop -> exit at stop (STOP_HIT).
  3. Intraday target hit:   else if target > 0 and high >= target -> exit at target (TARGET_HIT).
     (If both stop and target are reachable in the same bar, stop is assumed first.)
  4. Horizon time exit:     if days_held >= horizon_days -> exit at close (TIME_EXIT).
  5. ASM/GSM/T2T restriction: exit at open/close (RESTRICTED).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from trader.ledger.cost_model import TradeType, calculate_trade_cost, slippage_amount
from trader.ledger.paper_trade import PaperTradingLedger, Position, SimulatedFill

logger = logging.getLogger(__name__)


@dataclass
class ExitTrigger:
    ticker: str
    exit_date: str
    exit_price: float
    reason: str        # "STOP_HIT" | "TARGET_HIT" | "TIME_EXIT" | "RESTRICTED"
    gapped: bool = False
    days_held: int = 0


def evaluate_exit_bars(
    pos: Position,
    bars: list[dict[str, Any]],
    is_restricted: bool = False,
) -> ExitTrigger | None:
    """
    Evaluate a chronological list of daily OHLC bars for an open position.

    Each bar dict must have keys: date (str), open (float), high (float),
    low (float), close (float).
    Returns an ExitTrigger on the first bar that triggers an exit, or None.
    """
    if pos.qty <= 0:
        return None

    days_held = pos.days_held
    for bar in bars:
        bar_date = str(bar["date"])
        # Never evaluate the entry bar itself if entry was at that day's open?
        # Actually, a position filled at today's open IS exposed to today's high/low/close.
        # Skip only bars strictly before entry_date.
        if bar_date < pos.entry_date:
            continue

        bar_open = float(bar["open"])
        bar_high = float(bar["high"])
        bar_low = float(bar["low"])
        bar_close = float(bar["close"])

        if is_restricted:
            return ExitTrigger(
                ticker=pos.ticker,
                exit_date=bar_date,
                exit_price=bar_open if bar_open > 0 else bar_close,
                reason="RESTRICTED",
                gapped=False,
                days_held=days_held,
            )

        # 1. Gap-down through stop
        if pos.stop_loss_price > 0 and bar_open <= pos.stop_loss_price:
            return ExitTrigger(
                ticker=pos.ticker,
                exit_date=bar_date,
                exit_price=bar_open,
                reason="STOP_HIT",
                gapped=True,
                days_held=days_held,
            )

        # 2. Intraday stop hit (checked BEFORE target if both reachable)
        if pos.stop_loss_price > 0 and bar_low <= pos.stop_loss_price:
            return ExitTrigger(
                ticker=pos.ticker,
                exit_date=bar_date,
                exit_price=pos.stop_loss_price,
                reason="STOP_HIT",
                gapped=False,
                days_held=days_held,
            )

        # 3. Target 1 hit
        if pos.target_price > 0 and bar_high >= pos.target_price:
            return ExitTrigger(
                ticker=pos.ticker,
                exit_date=bar_date,
                exit_price=pos.target_price,
                reason="TARGET_HIT",
                gapped=False,
                days_held=days_held,
            )

        days_held += 1
        pos.current_price = bar_close

        # 4. Horizon time exit
        if pos.horizon_days > 0 and days_held >= pos.horizon_days:
            return ExitTrigger(
                ticker=pos.ticker,
                exit_date=bar_date,
                exit_price=bar_close,
                reason="TIME_EXIT",
                gapped=False,
                days_held=days_held,
            )

    pos.days_held = days_held
    return None


def compute_r_multiple(
    entry_price: float,
    exit_price: float,
    stop_loss_price: float,
) -> float:
    """Compute realised R-multiple: (exit - entry) / (entry - stop)."""
    risk_per_share = entry_price - stop_loss_price
    if risk_per_share <= 0:
        return 0.0
    return round((exit_price - entry_price) / risk_per_share, 4)


def compute_realised_pnl_inr(
    entry_avg_price: float,
    qty: int,
    exit_price: float,
    exit_cost_inr: float,
    entry_cost_inr: float = 0.0,
) -> float:
    """
    Canonical realised P&L formula (net of both entry and exit costs):
      (exit_price * qty - exit_cost_inr) - (entry_avg_price * qty + entry_cost_inr)
    """
    gross_exit = exit_price * qty
    gross_entry = entry_avg_price * qty
    return round((gross_exit - exit_cost_inr) - (gross_entry + entry_cost_inr), 2)


def execute_exit(
    ledger: PaperTradingLedger,
    pos: Position,
    trigger: ExitTrigger,
) -> SimulatedFill | None:
    """
    Execute a deterministic exit fill on the ledger for the triggered ExitTrigger.
    """
    if pos.qty <= 0:
        return None

    exit_key = f"exit:{pos.entry_fill_date or pos.entry_date}:{trigger.exit_date}"
    fill = ledger.simulate_fill(
        ticker=pos.ticker,
        decision="EXIT",
        quantity_shares=pos.qty,
        close_price=trigger.exit_price,
        reason=trigger.reason,
        trade_date_override=trigger.exit_date,
        order_id=exit_key,
    )
    if fill is None:
        return None

    # Canonical realised P&L net of BOTH entry and exit costs
    realised_pnl = compute_realised_pnl_inr(
        entry_avg_price=pos.avg_price,
        qty=fill.qty,
        exit_price=fill.fill_price,
        exit_cost_inr=fill.total_cost_inr,
        entry_cost_inr=pos.entry_cost_inr,
    )
    r_mult = compute_r_multiple(pos.avg_price, fill.fill_price, pos.stop_loss_price)

    ledger.update_positions(
        fill,
        exit_reason=trigger.reason,
        exit_date=trigger.exit_date,
        exit_price=fill.fill_price,
        realised_pnl_inr=realised_pnl,
        r_multiple=r_mult,
    )
    logger.info(
        "[exits] %s %s @ ₹%.2f (gapped=%s) | PnL=₹%.2f | R=%.2f",
        pos.ticker, trigger.reason, fill.fill_price, trigger.gapped, realised_pnl, r_mult,
    )
    return fill
