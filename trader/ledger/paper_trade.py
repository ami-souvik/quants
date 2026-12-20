"""
Paper-trading ledger: simulated fills, position management, NAV calculation.

All fills are SIMULATED — no broker API is called.

Fill price policy:
  BUY  → queued post-close and filled at the next session's open + 3 bps slippage
  EXIT → stop-loss / target / time-exit / open price − 3 bps slippage
  HOLD / SKIP → no fill generated

Position state is maintained in memory during a single daily run and
persisted to PostgreSQL after each ticker via the orchestration layer.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from trader.config.settings import get_settings
from trader.discovery.universe import get_ticker_meta
from trader.ledger.circuit_breaker import (
    CircuitBreakerStatus,
    check_circuit_breakers,
    enforce_decision,
)
from trader.ledger.cost_model import (
    TradeType,
    calculate_trade_cost,
    slippage_amount,
)
from trader.wallet import PaperWallet, Wallet
from trader.wallet.base import deterministic_id

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


# ── Data classes ───────────────────────────────────────────────────────────────

@dataclass
class Position:
    ticker: str
    sector: str
    qty: int
    avg_price: float
    entry_date: str           # "yyyy-mm-dd"
    days_held: int
    stop_loss_price: float
    target_price: float
    kill_conditions: list[str] = field(default_factory=list)
    horizon_days: int = 3
    current_price: float = 0.0  # updated each day before NAV calculation
    status: str = "OPEN"        # "OPEN" | "STOP_HIT" | "TARGET_HIT" | "TIME_EXIT" | "RESTRICTED"
    exit_reason: str | None = None
    entry_fill_date: str | None = None
    exit_date: str | None = None
    exit_price: float | None = None
    realised_pnl_inr: float | None = None
    r_multiple: float | None = None
    entry_cost_inr: float = 0.0


@dataclass
class SimulatedFill:
    ticker: str
    side: str                 # "BUY" or "EXIT"
    qty: int
    fill_price: float         # execution price including slippage
    trade_value_inr: float
    regulatory_cost_inr: float
    slippage_inr: float       # reporting only (already reflected in fill_price)
    total_cost_inr: float     # regulatory charges ONLY (excludes slippage to avoid double-counting)
    cost_bps: float           # regulatory_cost / trade_value × 10000
    product_type: str         # always "CNC" in Phase 1
    trade_id: str
    trade_date: str           # "yyyy-mm-dd"
    reason: str = "ENTRY"     # "ENTRY" | "STOP_HIT" | "TARGET_HIT" | "TIME_EXIT" | "RESTRICTED"
    slippage_bps: float = 3.0

    def as_dict(self) -> dict:
        return {
            "ticker": self.ticker,
            "side": self.side,
            "qty": self.qty,
            "fill_price": self.fill_price,
            "trade_value_inr": self.trade_value_inr,
            "regulatory_cost_inr": self.regulatory_cost_inr,
            "slippage_inr": self.slippage_inr,
            "slippage_bps": self.slippage_bps,
            "total_cost_inr": self.total_cost_inr,
            "cost_bps": self.cost_bps,
            "product_type": self.product_type,
            "trade_id": self.trade_id,
            "trade_date": self.trade_date,
            "reason": self.reason,
        }


@dataclass
class NAVSnapshot:
    nav_inr: float
    cash_inr: float
    equity_value_inr: float
    open_positions: int
    daily_return_pct: float
    cumulative_return_pct: float
    drawdown_pct: float           # zero or negative value; 0 = at peak
    peak_nav_inr: float

    def as_dict(self) -> dict:
        return {
            "nav_inr": self.nav_inr,
            "cash_inr": self.cash_inr,
            "equity_value_inr": self.equity_value_inr,
            "open_positions": self.open_positions,
            "daily_return_pct": self.daily_return_pct,
            "cumulative_return_pct": self.cumulative_return_pct,
            "drawdown_pct": self.drawdown_pct,
            "peak_nav_inr": self.peak_nav_inr,
        }


# ── PaperTradingLedger ─────────────────────────────────────────────────────────

class PaperTradingLedger:
    """
    Maintains the in-memory paper-trading portfolio state during a daily run.

    Lifecycle:
      1. Instantiate with the persisted state from DynamoDB (or initial state).
      2. For each ticker: call simulate_fill() → update_positions().
      3. At end of run: call calculate_nav() → persist the NAV snapshot.
    """

    def __init__(
        self,
        cash_inr: float,
        positions: dict[str, Position],
        peak_nav_inr: float,
        initial_capital_inr: float,
        trade_date: str,
        wallet: Wallet | None = None,
    ) -> None:
        self._settings = get_settings()
        self.wallet: Wallet = wallet if wallet is not None else PaperWallet(cash_inr)
        self.positions: dict[str, Position] = positions  # ticker → Position
        self.peak_nav_inr = peak_nav_inr
        self.initial_capital = initial_capital_inr
        self.trade_date = trade_date
        self.fills: list[SimulatedFill] = []

    @property
    def cash_inr(self) -> float:
        return self.wallet.balance()

    @cash_inr.setter
    def cash_inr(self, value: float) -> None:
        if isinstance(self.wallet, PaperWallet):
            self.wallet.set_balance(value)
        else:
            self.wallet = PaperWallet(value)

    # ── Factory ───────────────────────────────────────────────────────────────

    @classmethod
    def from_scratch(cls, trade_date: str) -> "PaperTradingLedger":
        """Create a fresh ledger with initial capital, no positions."""
        settings = get_settings()
        capital = settings.initial_capital_inr
        return cls(
            cash_inr=capital,
            positions={},
            peak_nav_inr=capital,
            initial_capital_inr=capital,
            trade_date=trade_date,
        )

    @classmethod
    def from_dynamo_snapshot(
        cls,
        nav_item: dict,
        position_items: list[dict],
        trade_date: str,
    ) -> "PaperTradingLedger":
        """Reconstruct the ledger from items persisted at end of previous run."""
        settings = get_settings()

        positions: dict[str, Position] = {}
        for item in position_items:
            ticker = item.get("ticker") or item.get("PK", "").removeprefix("TICKER#")
            if not ticker:
                continue
            sector = item.get("sector") or get_ticker_meta(ticker).sector
            positions[ticker] = Position(
                ticker=ticker,
                sector=sector,
                qty=int(item.get("qty", 0)),
                avg_price=float(item.get("avg_price", 0)),
                entry_date=str(item.get("entry_date", trade_date)),
                days_held=int(item.get("days_held", 0)),
                stop_loss_price=float(item.get("stop_loss_price", 0)),
                target_price=float(item.get("target_price", 0)),
                kill_conditions=list(item.get("kill_conditions", [])),
                horizon_days=int(item.get("horizon_days", 3)),
                current_price=float(item.get("current_price", item.get("avg_price", 0))),
                status=str(item.get("status", "OPEN")),
                exit_reason=item.get("exit_reason"),
                entry_fill_date=item.get("entry_fill_date"),
                exit_date=item.get("exit_date"),
                exit_price=float(item["exit_price"]) if item.get("exit_price") is not None else None,
                realised_pnl_inr=float(item["realised_pnl_inr"]) if item.get("realised_pnl_inr") is not None else None,
                r_multiple=float(item["r_multiple"]) if item.get("r_multiple") is not None else None,
                entry_cost_inr=float(item.get("entry_cost_inr") or 0.0),
            )

        cash = float(nav_item.get("cash_inr", settings.initial_capital_inr))
        peak_raw = nav_item.get("peak_nav_inr")
        peak = float(peak_raw) if peak_raw is not None and float(peak_raw) > 0 else float(
            nav_item.get("nav_inr", settings.initial_capital_inr)
        )

        return cls(
            cash_inr=cash,
            positions=positions,
            peak_nav_inr=peak,
            initial_capital_inr=settings.initial_capital_inr,
            trade_date=trade_date,
        )

    # Alias for modern snapshot restore
    from_snapshot = from_dynamo_snapshot


    # ── Portfolio snapshot (input to PM agent) ────────────────────────────────

    def portfolio_snapshot(self, current_prices: dict[str, float] | None = None) -> dict:
        """
        Return a dict summarising the portfolio for use as PM agent context.
        Pass current_prices to get accurate NAV; omit to use avg_price as proxy.
        """
        self._update_current_prices(current_prices or {})
        nav = self._nav_inr()
        equity = sum(
            p.qty * p.current_price for p in self.positions.values() if p.qty > 0
        )
        drawdown = self._drawdown_pct(nav)
        return {
            "cash_inr": self.cash_inr,
            "equity_value_inr": equity,
            "nav_inr": nav,
            "open_positions": len([p for p in self.positions.values() if p.qty > 0]),
            "drawdown_pct": drawdown,
        }

    def current_position_for(self, ticker: str) -> dict:
        """Return the current position for a ticker, or empty dict if none."""
        pos = self.positions.get(ticker)
        if pos is None or pos.qty == 0:
            return {}
        return {
            "qty": pos.qty,
            "avg_price": pos.avg_price,
            "entry_date": pos.entry_date,
            "days_held": pos.days_held,
            "stop_loss_price": pos.stop_loss_price,
            "target_price": pos.target_price,
            "kill_conditions": pos.kill_conditions,
        }

    # ── Fill simulation ───────────────────────────────────────────────────────

    def fill_pending_order(
        self,
        order: dict,
        open_price: float,
        trade_date: str | None = None,
        max_positions: int | None = None,
    ) -> tuple[SimulatedFill | None, str | None]:
        """
        Attempt to fill a queued BUY order at today's session open + 3 bps slippage.

        Re-validates the open gap rule:
          - If open_price > entry_high * 1.015 -> cancel ("EXPIRED · gap above zone")
          - If open_price <= stop             -> cancel ("EXPIRED · opened below stop")

        Returns (SimulatedFill, None) on fill, or (None, expiry_reason) on cancellation.
        """
        symbol = str(order.get("symbol", "")).upper()
        qty = int(order.get("qty", 0))
        entry_high = float(order.get("entry_high", 0.0))
        stop = float(order.get("stop", 0.0))
        target1 = float(order.get("target1", 0.0))
        horizon_days = int(order.get("horizon_days", 5))
        kill_conditions = list(order.get("kill_conditions", []))
        sector = str(order.get("sector", ""))

        if open_price <= 0:
            return None, "EXPIRED · invalid open price"

        if entry_high > 0 and open_price > entry_high * 1.015:
            logger.info(
                "[ledger] Order expired for %s: open ₹%.2f > entry_high*1.015 (₹%.2f)",
                symbol, open_price, entry_high * 1.015,
            )
            return None, "EXPIRED · gap above zone"

        if stop > 0 and open_price <= stop:
            logger.info(
                "[ledger] Order expired for %s: open ₹%.2f <= stop ₹%.2f",
                symbol, open_price, stop,
            )
            return None, "EXPIRED · opened below stop"

        fill = self.simulate_fill(
            ticker=symbol,
            decision="BUY",
            quantity_shares=qty,
            close_price=open_price,
            stop_loss_price=stop,
            target_price=target1,
            kill_conditions=kill_conditions,
            horizon_days=horizon_days,
            reason="ENTRY",
            trade_date_override=trade_date,
            order_id=order.get("id"),
        )
        if fill is None:
            return None, "EXPIRED · invalid qty"

        before_len = len(self.fills)
        self.update_positions(
            fill,
            stop_loss_price=stop,
            target_price=target1,
            kill_conditions=kill_conditions,
            horizon_days=horizon_days,
            max_positions=max_positions,
            sector_override=sector or None,
        )
        if len(self.fills) < before_len:
            return None, "EXPIRED · portfolio limit or cash"

        return fill, None

    def simulate_fill(
        self,
        ticker: str,
        decision: str,
        quantity_shares: int,
        close_price: float,
        stop_loss_price: float = 0.0,
        target_price: float = 0.0,
        kill_conditions: list[str] | None = None,
        horizon_days: int = 3,
        reason: str = "ENTRY",
        trade_date_override: str | None = None,
        order_id: str | int | None = None,
        instance_id: str | None = None,
    ) -> SimulatedFill | None:
        """
        Low-level fill primitive. Pipeline code must use `fill_pending_order`
        or `execute_exit`. Never pass a same-day close as a BUY price.

        Returns a SimulatedFill for BUY or EXIT decisions; None for HOLD/SKIP.
        """
        if decision not in ("BUY", "EXIT"):
            return None

        if quantity_shares <= 0 and decision == "BUY":
            logger.warning("[ledger] BUY with qty=0 for %s — skipping fill", ticker)
            return None

        # Apply slippage: BUY pays more, EXIT receives less
        slippage_bps = 3
        if decision == "BUY":
            fill_price = close_price * (1 + slippage_bps / 10_000)
            qty = quantity_shares
        else:
            # EXIT: close out the current position
            pos = self.positions.get(ticker)
            if pos is None or pos.qty == 0:
                logger.warning("[ledger] EXIT for %s but no open position", ticker)
                return None
            fill_price = close_price * (1 - slippage_bps / 10_000)
            qty = pos.qty

        # Round execution price first so trade_value == fill_price * qty to the paisa
        fill_price_r = round(fill_price, 2)
        trade_value = round(fill_price_r * qty, 2)
        # Reporting-only slippage measure vs un-slipped reference price; already baked into fill_price
        slippage_inr = float(slippage_amount(close_price * qty, bps=slippage_bps))

        side = "BUY" if decision == "BUY" else "SELL"
        cost_breakdown = calculate_trade_cost(trade_value, TradeType.DELIVERY, side)
        regulatory_cost = float(cost_breakdown.total)
        # Cash cost excludes slippage so slippage is never double-counted (it is already in fill_price)
        total_cost = regulatory_cost
        cost_bps = (total_cost / trade_value * 10_000) if trade_value > 0 else 0.0

        inst = instance_id or self._settings.instance_id
        trade_dt = trade_date_override or self.trade_date
        fill_reason = reason if decision == "EXIT" else "ENTRY"
        seq_key = f"ord:{order_id}" if order_id is not None else f"seq:{len(self.fills)}"
        trade_id = deterministic_id("trade", inst, trade_dt, ticker.upper(), side, fill_reason, seq_key)

        fill = SimulatedFill(
            ticker=ticker,
            side=side,
            qty=qty,
            fill_price=fill_price_r,
            trade_value_inr=trade_value,
            regulatory_cost_inr=round(regulatory_cost, 2),
            slippage_inr=round(slippage_inr, 2),
            total_cost_inr=round(total_cost, 2),
            cost_bps=round(cost_bps, 2),
            product_type="CNC",
            trade_id=trade_id,
            trade_date=trade_dt,
            reason=fill_reason,
            slippage_bps=float(slippage_bps),
        )

        logger.info(
            "[ledger] Fill: %s %s %d @ %.2f (TV=₹%.0f, cost=₹%.2f / %.1f bps)",
            ticker, side, qty, fill_price, trade_value, total_cost, cost_bps,
        )
        self.fills.append(fill)
        return fill

    def update_positions(
        self,
        fill: SimulatedFill,
        stop_loss_price: float = 0.0,
        target_price: float = 0.0,
        kill_conditions: list[str] | None = None,
        horizon_days: int = 3,
        max_positions: int | None = None,
        sector_override: str | None = None,
        exit_reason: str | None = None,
        exit_date: str | None = None,
        exit_price: float | None = None,
        realised_pnl_inr: float | None = None,
        r_multiple: float | None = None,
    ) -> None:
        """
        Apply a fill to the in-memory position book and adjust cash.

        BUY  → open or add to position; deduct cash
        SELL → close position; add proceeds to cash
        """
        settings = self._settings
        max_pos_limit = max_positions if max_positions is not None else settings.max_open_positions
        ticker = fill.ticker

        if fill.side == "BUY":
            total_outlay = fill.trade_value_inr + fill.total_cost_inr

            # Enforce max-positions limit (treat closed qty==0 entries as not holding a slot)
            existing = self.positions.get(ticker)
            open_count = sum(1 for p in self.positions.values() if p.qty > 0)
            if (existing is None or existing.qty == 0) and open_count >= max_pos_limit:
                logger.warning(
                    "[ledger] Max positions (%d) reached — BUY for %s rejected",
                    max_pos_limit, ticker,
                )
                self.fills.pop()  # remove the fill we just added
                return

            if not self.wallet.can_afford(total_outlay):
                logger.warning(
                    "[ledger] Insufficient cash for %s BUY (need ₹%.0f, have ₹%.0f)",
                    ticker, total_outlay, self.cash_inr,
                )
                self.fills.pop()
                return

            if existing and existing.qty > 0:
                # Add to existing position (weighted avg price + accumulated entry cost)
                total_qty = existing.qty + fill.qty
                new_avg = (existing.avg_price * existing.qty + fill.fill_price * fill.qty) / total_qty
                existing.qty = total_qty
                existing.avg_price = round(new_avg, 2)
                existing.entry_cost_inr = round(existing.entry_cost_inr + fill.total_cost_inr, 2)
            else:
                sector = sector_override or get_ticker_meta(ticker).sector
                self.positions[ticker] = Position(
                    ticker=ticker,
                    sector=sector,
                    qty=fill.qty,
                    avg_price=fill.fill_price,
                    entry_date=fill.trade_date,
                    entry_fill_date=fill.trade_date,
                    days_held=0,
                    stop_loss_price=stop_loss_price,
                    target_price=target_price,
                    kill_conditions=kill_conditions or [],
                    horizon_days=horizon_days,
                    current_price=fill.fill_price,
                    status="OPEN",
                    entry_cost_inr=round(fill.total_cost_inr, 2),
                )

            self.wallet.debit(
                total_outlay,
                reference=f"BUY:{ticker}",
                metadata={"trade_id": fill.trade_id, "qty": fill.qty, "fill_price": fill.fill_price},
            )

        elif fill.side == "SELL":
            pos = self.positions.get(ticker)
            if pos is None or pos.qty == 0:
                return

            proceeds = fill.trade_value_inr - fill.total_cost_inr
            self.wallet.credit(
                proceeds,
                reference=f"SELL:{ticker}",
                metadata={"trade_id": fill.trade_id, "qty": fill.qty, "fill_price": fill.fill_price},
            )

            # Close the position
            pos.qty = 0
            pos.status = exit_reason or fill.reason or "TIME_EXIT"
            pos.exit_reason = exit_reason or fill.reason
            pos.exit_date = exit_date or fill.trade_date
            pos.exit_price = exit_price if exit_price is not None else fill.fill_price
            pos.realised_pnl_inr = realised_pnl_inr
            pos.r_multiple = r_multiple

    def advance_day(self, current_prices: dict[str, float]) -> None:
        """
        Called at the start of each daily run to:
        - Update current prices
        - Increment days_held for open positions
        - Auto-exit any positions held beyond max_hold_days
        """
        settings = self._settings
        self._update_current_prices(current_prices)

        for ticker, pos in list(self.positions.items()):
            if pos.qty == 0:
                continue
            pos.days_held += 1

            if pos.days_held > settings.max_hold_days:
                logger.info(
                    "[ledger] Auto-exit %s: held %d days (max=%d)",
                    ticker, pos.days_held, settings.max_hold_days,
                )
                # The orchestration will pick this up via the position dict
                # and generate an EXIT decision in the graph.
                pos.days_held = settings.max_hold_days  # cap to signal auto-exit

    # ── NAV calculation ───────────────────────────────────────────────────────

    def calculate_nav(
        self,
        current_prices: dict[str, float],
        previous_nav_inr: float | None = None,
    ) -> NAVSnapshot:
        """
        Compute the current NAV and return a snapshot.

        Args:
            current_prices:    {ticker: close_price} for all tickers.
            previous_nav_inr:  Yesterday's NAV; used for daily_return_pct.
        """
        self._update_current_prices(current_prices)
        nav = self._nav_inr()
        equity = sum(
            p.qty * p.current_price for p in self.positions.values() if p.qty > 0
        )
        open_count = sum(1 for p in self.positions.values() if p.qty > 0)

        # Update peak NAV
        if nav > self.peak_nav_inr:
            self.peak_nav_inr = nav

        cumulative_return = (nav - self.initial_capital) / self.initial_capital * 100
        drawdown = self._drawdown_pct(nav)
        daily_return = (
            (nav - previous_nav_inr) / previous_nav_inr * 100
            if previous_nav_inr and previous_nav_inr > 0
            else 0.0
        )

        return NAVSnapshot(
            nav_inr=round(nav, 2),
            cash_inr=round(self.cash_inr, 2),
            equity_value_inr=round(equity, 2),
            open_positions=open_count,
            daily_return_pct=round(daily_return, 4),
            cumulative_return_pct=round(cumulative_return, 4),
            drawdown_pct=round(drawdown, 4),
            peak_nav_inr=round(self.peak_nav_inr, 2),
        )

    def check_circuit_breakers(
        self,
        ticker: str,
        is_restricted: bool,
        daily_llm_cost_usd: float,
    ) -> CircuitBreakerStatus:
        """Evaluate circuit breakers for the given ticker against the current portfolio."""
        ticker_sector = get_ticker_meta(ticker).sector

        nav = self._nav_inr()
        drawdown = self._drawdown_pct(nav)

        pos_data = {
            sym: {
                "qty": p.qty,
                "avg_price": p.avg_price,
                "current_price": p.current_price if p.current_price > 0 else p.avg_price,
                "sector": p.sector,
            }
            for sym, p in self.positions.items()
            if p.qty > 0
        }

        return check_circuit_breakers(
            ticker=ticker,
            ticker_sector=ticker_sector,
            is_restricted=is_restricted,
            drawdown_pct=drawdown,
            nav_inr=nav,
            positions=pos_data,
            daily_llm_cost_usd=daily_llm_cost_usd,
        )

    # ── Position serialisation for DynamoDB ───────────────────────────────────

    def open_positions_as_dicts(self) -> list[dict]:
        """Return all open positions as a list of dicts for Postgres persistence."""
        result = []
        for ticker, pos in self.positions.items():
            if pos.qty == 0:
                continue
            cur_price = pos.current_price if pos.current_price > 0 else pos.avg_price
            unr_inr = round((cur_price - pos.avg_price) * pos.qty, 2)
            unr_pct = (
                round(((cur_price - pos.avg_price) / pos.avg_price) * 100.0, 4)
                if pos.avg_price > 0 else 0.0
            )
            result.append({
                "ticker": ticker,
                "sector": pos.sector,
                "qty": pos.qty,
                "avg_price": pos.avg_price,
                "entry_date": pos.entry_date,
                "days_held": pos.days_held,
                "stop_loss_price": pos.stop_loss_price,
                "target_price": pos.target_price,
                "kill_conditions": pos.kill_conditions,
                "horizon_days": pos.horizon_days,
                "current_price": cur_price,
                "unrealized_pnl_inr": unr_inr,
                "unrealized_pnl_pct": unr_pct,
                "status": pos.status,
                "exit_reason": pos.exit_reason,
                "entry_fill_date": pos.entry_fill_date,
                "exit_date": pos.exit_date,
                "exit_price": pos.exit_price,
                "realised_pnl_inr": pos.realised_pnl_inr,
                "r_multiple": pos.r_multiple,
                "entry_cost_inr": pos.entry_cost_inr,
            })
        return result

    # ── Private helpers ───────────────────────────────────────────────────────

    def _nav_inr(self) -> float:
        equity = sum(
            p.qty * (p.current_price if p.current_price > 0 else p.avg_price)
            for p in self.positions.values()
            if p.qty > 0
        )
        return self.cash_inr + equity

    def _drawdown_pct(self, current_nav: float) -> float:
        """Return drawdown as zero or negative percentage (e.g., -11.2 for 11.2% drawdown)."""
        if self.peak_nav_inr <= 0 or current_nav >= self.peak_nav_inr:
            return 0.0
        drawdown = (current_nav - self.peak_nav_inr) / self.peak_nav_inr * 100
        return min(0.0, round(drawdown, 4))

    def _update_current_prices(self, prices: dict[str, float]) -> None:
        for ticker, pos in self.positions.items():
            if pos.qty > 0 and ticker in prices:
                pos.current_price = prices[ticker]
