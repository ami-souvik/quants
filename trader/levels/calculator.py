"""
Deterministic entry zone, stop-loss, targets, R:R, and position sizing (WS3).

The LLM may suggest levels, but Python code computes the authoritative levels
from OHLCV series and investor rules, stores both, and records the delta.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from trader.config.rules import EffectiveRules, get_effective_rules
from trader.ledger.cost_model import TradeType, calculate_trade_cost, slippage_amount


@dataclass
class LevelsResult:
    entry_low: float
    entry_high: float
    stop_loss: float
    stop_distance_pct: float
    target1: float
    target2: float
    gross_rr: float
    net_rr: float                   # after ~28 bps round-trip costs
    qty: int
    position_value_inr: float
    sizing_note: str                # "risk_rule" | "autopilot_cap_10pct" | "hard_cap_15pct" | "zero_qty"
    llm_suggested_stop: float | None = None
    llm_suggested_target: float | None = None
    stop_diff_pct: float | None = None
    target_diff_pct: float | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "entry_low": self.entry_low,
            "entry_high": self.entry_high,
            "stop_loss": self.stop_loss,
            "stop_distance_pct": self.stop_distance_pct,
            "target1": self.target1,
            "target2": self.target2,
            "gross_rr": self.gross_rr,
            "net_rr": self.net_rr,
            "qty": self.qty,
            "position_value_inr": self.position_value_inr,
            "sizing_note": self.sizing_note,
            "llm_suggested_stop": self.llm_suggested_stop,
            "llm_suggested_target": self.llm_suggested_target,
            "stop_diff_pct": self.stop_diff_pct,
            "target_diff_pct": self.target_diff_pct,
            "details": self.details,
        }


def compute_atr(bars: list[dict[str, Any]], period: int = 14) -> float:
    """Compute Average True Range (ATR) from chronological OHLC bars."""
    if len(bars) < 2:
        if not bars:
            return 0.0
        return max(0.0, float(bars[-1]["high"]) - float(bars[-1]["low"]))

    trs: list[float] = []
    for i in range(1, len(bars)):
        high = float(bars[i]["high"])
        low = float(bars[i]["low"])
        prev_close = float(bars[i - 1]["close"])
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)

    recent = trs[-period:] if len(trs) >= period else trs
    return sum(recent) / len(recent) if recent else 0.0


def _find_swing_lows(bars: list[dict[str, Any]], lookback: int = 20) -> list[float]:
    window = bars[-lookback:] if len(bars) >= lookback else bars
    lows: list[float] = []
    for i in range(1, len(window) - 1):
        l_prev = float(window[i - 1]["low"])
        l_curr = float(window[i]["low"])
        l_next = float(window[i + 1]["low"])
        if l_curr <= l_prev and l_curr <= l_next:
            lows.append(l_curr)
    if not lows and window:
        lows.append(min(float(b["low"]) for b in window))
    return sorted(set(lows))


def _find_swing_highs(bars: list[dict[str, Any]], lookback: int = 40) -> list[float]:
    window = bars[-lookback:] if len(bars) >= lookback else bars
    highs: list[float] = []
    for i in range(1, len(window) - 1):
        h_prev = float(window[i - 1]["high"])
        h_curr = float(window[i]["high"])
        h_next = float(window[i + 1]["high"])
        if h_curr >= h_prev and h_curr >= h_next:
            highs.append(h_curr)
    if not highs and window:
        highs.append(max(float(b["high"]) for b in window))
    return sorted(set(highs))


def compute_levels_and_size(
    bars: list[dict[str, Any]],
    nav_inr: float,
    rules: EffectiveRules | None = None,
    llm_stop: float | None = None,
    llm_target: float | None = None,
) -> LevelsResult:
    """
    Deterministically compute entry zone, stop-loss, targets, R:R, and share count.

    Args:
        bars: Chronological OHLCV bars (each dict has open, high, low, close).
        nav_inr: Current portfolio NAV (or capital) in INR.
        rules: EffectiveRules from profile + settings + overrides.
        llm_stop: Optional stop suggested by LLM (recorded for comparison only).
        llm_target: Optional target suggested by LLM (recorded for comparison only).
    """
    eff = rules or get_effective_rules()
    if not bars:
        return LevelsResult(
            entry_low=0.0, entry_high=0.0, stop_loss=0.0, stop_distance_pct=0.0,
            target1=0.0, target2=0.0, gross_rr=0.0, net_rr=0.0,
            qty=0, position_value_inr=0.0, sizing_note="zero_qty",
            llm_suggested_stop=llm_stop, llm_suggested_target=llm_target,
        )

    last_close = float(bars[-1]["close"])
    atr = compute_atr(bars, period=14)
    if atr <= 0:
        atr = last_close * 0.02

    swing_lows = _find_swing_lows(bars, lookback=20)
    swing_highs = _find_swing_highs(bars, lookback=40)

    # Nearest support below or at last_close
    supports_below = [s for s in swing_lows if s <= last_close]
    nearest_support = supports_below[-1] if supports_below else last_close - atr

    # Breakout/retest level: recent 10-bar high or last_close
    recent_10_high = max(float(b["high"]) for b in bars[-10:]) if len(bars) >= 1 else last_close
    entry_low = round(max(nearest_support, last_close - 0.5 * atr), 2)
    entry_high = round(max(last_close, min(recent_10_high, last_close + 0.3 * atr)), 2)
    if entry_low > entry_high:
        entry_low, entry_high = round(last_close * 0.99, 2), round(last_close * 1.005, 2)

    # Stop-loss: below latest swing low or 1.5-2x ATR, whichever fits horizon rule
    atr_stop = last_close - 1.75 * atr
    swing_stop = nearest_support - 0.25 * atr
    max_stop_floor = entry_high * (1.0 - eff.max_stop_pct)

    if eff.stop_method == "atr_only":
        raw_stop = atr_stop
    elif eff.stop_method == "swing_low_only":
        raw_stop = swing_stop
    else:
        # Pick the tighter/safer of swing_stop and atr_stop that respects horizon max_stop_pct
        candidates = [s for s in (swing_stop, atr_stop) if s >= max_stop_floor and s < entry_high]
        raw_stop = max(candidates) if candidates else max(max_stop_floor, min(swing_stop, atr_stop))

    stop_loss = round(max(0.01, min(raw_stop, entry_high * 0.99)), 2)
    stop_distance = entry_high - stop_loss
    stop_distance_pct = round((stop_distance / entry_high) * 100, 2) if entry_high > 0 else 0.0

    # Target 1: nearest resistance above entry_high (or measured move >= 2R)
    resistances_above = [r for r in swing_highs if r > entry_high * 1.01]
    min_target1 = entry_high + 2.1 * stop_distance
    if resistances_above and resistances_above[0] >= entry_high + 1.5 * stop_distance:
        target1 = round(resistances_above[0], 2)
        target_method = "resistance"
    else:
        target1 = round(min_target1, 2)
        target_method = "measured_move"

    # Target 2: measured move (entry_high + 1.5 * (target1 - entry_high))
    measured_move = target1 + 0.5 * (target1 - entry_high)
    if len(resistances_above) >= 2 and resistances_above[1] > target1:
        target2 = round(max(resistances_above[1], measured_move), 2)
    else:
        target2 = round(measured_move, 2)

    # Reward-to-risk (gross and net of round-trip costs)
    gross_reward = max(0.0, target1 - entry_high)
    gross_rr = round(gross_reward / stop_distance, 2) if stop_distance > 0 else 0.0

    # Estimate round-trip cost per share (~28 bps + 6 bps slippage = ~34 bps)
    cost_entry_component = entry_high * (eff.round_trip_cost_bps / 10_000)
    cost_exit_slippage_component = target1 * (3.0 / 10_000)
    cost_per_share = cost_entry_component + cost_exit_slippage_component
    net_reward = max(0.0, gross_reward - cost_per_share)
    net_risk = stop_distance + cost_per_share
    net_rr = round(net_reward / net_risk, 2) if net_risk > 0 else 0.0

    # Position sizing: floor(capital * risk_pct / (entry_high - stop))
    risk_budget_inr = eff.capital_inr * eff.risk_pct
    risk_qty = math.floor(risk_budget_inr / stop_distance) if stop_distance > 0 else 0

    autopilot_cap_inr = nav_inr * eff.autopilot_max_position_pct
    hard_cap_inr = nav_inr * eff.max_position_pct
    effective_cap_inr = min(autopilot_cap_inr, hard_cap_inr)
    cap_qty = math.floor(effective_cap_inr / entry_high) if entry_high > 0 else 0

    if risk_qty <= 0 or cap_qty <= 0:
        qty = 0
        sizing_note = "zero_qty"
    elif risk_qty <= cap_qty:
        qty = risk_qty
        sizing_note = "risk_rule"
    else:
        qty = cap_qty
        if autopilot_cap_inr <= hard_cap_inr:
            sizing_note = "autopilot_cap_10pct"
        else:
            sizing_note = "hard_cap_15pct"

    position_value_inr = round(qty * entry_high, 2)

    stop_diff_pct = (
        round(((stop_loss - llm_stop) / llm_stop) * 100, 2)
        if llm_stop and llm_stop > 0 else None
    )
    target_diff_pct = (
        round(((target1 - llm_target) / llm_target) * 100, 2)
        if llm_target and llm_target > 0 else None
    )

    return LevelsResult(
        entry_low=entry_low,
        entry_high=entry_high,
        stop_loss=stop_loss,
        stop_distance_pct=stop_distance_pct,
        target1=target1,
        target2=target2,
        gross_rr=gross_rr,
        net_rr=net_rr,
        qty=qty,
        position_value_inr=position_value_inr,
        sizing_note=sizing_note,
        llm_suggested_stop=llm_stop,
        llm_suggested_target=llm_target,
        stop_diff_pct=stop_diff_pct,
        target_diff_pct=target_diff_pct,
        details={
            "atr_14": round(atr, 2),
            "nearest_support": round(nearest_support, 2),
            "recent_10_high": round(recent_10_high, 2),
            "risk_budget_inr": round(risk_budget_inr, 2),
            "risk_qty": risk_qty,
            "cap_qty": cap_qty,
            "target_method": target_method,
            "resistances_considered": [round(r, 2) for r in resistances_above],
            "stop_distance": round(stop_distance, 4),
            "gross_reward": round(gross_reward, 4),
            "cost_entry_component": round(cost_entry_component, 4),
            "cost_exit_slippage_component": round(cost_exit_slippage_component, 4),
            "cost_per_share": round(cost_per_share, 4),
            "net_reward": round(net_reward, 4),
            "net_risk": round(net_risk, 4),
            "round_trip_cost_bps": eff.round_trip_cost_bps,
        },
    )
