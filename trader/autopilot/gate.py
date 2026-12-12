"""
Deterministic Autopilot Rules Gate (Section 5, WS6).

Evaluates every proposed BUY trade against rules G1..G14.
Returns a GateResult with one pass/fail line per rule.
A failed data lookup fails closed.
PM self-reported confidence is NEVER a gate input.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from trader.config.rules import EffectiveRules, get_effective_rules
from trader.discovery.calendar import EventCheckResult
from trader.levels.calculator import LevelsResult


@dataclass
class GateRuleResult:
    id: str
    name: str
    passed: bool
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass
class GateResult:
    symbol: str
    date: str
    outcome: str                     # "QUEUED" | "SKIPPED"
    rules: list[GateRuleResult] = field(default_factory=list)
    failing_rules: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.outcome == "QUEUED"

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "date": self.date,
            "outcome": self.outcome,
            "rules": [r.as_dict() for r in self.rules],
            "failing_rules": self.failing_rules,
        }


def _is_news_supportive(news: dict[str, Any]) -> bool:
    label = str(news.get("sentiment_label", "")).upper()
    return label in ("BULLISH", "SLIGHTLY_BULLISH")


def _is_tech_supportive(tech: dict[str, Any]) -> bool:
    return str(tech.get("technical_signal", "")).upper() == "BUY"


def _is_fund_supportive(fund: dict[str, Any]) -> bool:
    return str(fund.get("fundamental_bias", "")).upper() == "BULLISH"


def evaluate_autopilot_gate(
    *,
    symbol: str,
    sector: str,
    run_date: str,
    rules: EffectiveRules | None = None,
    levels: LevelsResult,
    scorecard_total: float,
    pm_samples: list[str],
    news_output: dict[str, Any],
    technical_output: dict[str, Any],
    fundamentals_output: dict[str, Any],
    bull_bear_output: dict[str, Any],
    # Portfolio & market state
    nav_inr: float,
    cash_inr: float,
    open_positions_count: int,
    circuit_breaker_buy_blocked: bool,
    circuit_breaker_reason: str = "",
    is_restricted: bool = False,
    restriction_status: str = "CLEAR",
    avg_traded_value_cr: float = 0.0,
    event_check: EventCheckResult | None = None,
    data_is_fresh: bool = True,
    is_circuit_locked: bool = False,
    new_entries_today: int = 0,
    sectors_entered_today: set[str] | None = None,
    recently_stopped_out: bool = False,
    weekly_return_pct: float = 0.0,
    daily_llm_cost_usd: float = 0.0,
) -> GateResult:
    """Evaluate all 14 autopilot gate rules G1..G14 and return GateResult."""
    eff = rules or get_effective_rules()
    results: list[GateRuleResult] = []
    sectors_today = sectors_entered_today or set()

    # G1: Autopilot enabled & PAPER_TRADING_MODE=true
    g1_ok = bool(eff.autopilot_enabled and eff.paper_trading_mode)
    results.append(GateRuleResult(
        id="G1",
        name="Autopilot & paper mode",
        passed=g1_ok,
        detail="Autopilot ON in paper mode" if g1_ok else "Autopilot paused or not in paper mode",
    ))

    # G2: No buy-blocking circuit breaker active
    g2_ok = not circuit_breaker_buy_blocked
    results.append(GateRuleResult(
        id="G2",
        name="Circuit breakers",
        passed=g2_ok,
        detail="No buy-blocking breaker active" if g2_ok else (circuit_breaker_reason or "Breaker active"),
    ))

    # G3: Not ASM/GSM/T2T (UNKNOWN fails closed) and liquidity >= min_avg_traded_value_cr
    eff_restricted = is_restricted or (restriction_status in ("RESTRICTED", "UNKNOWN"))
    g3_ok = (not eff_restricted) and (avg_traded_value_cr >= eff.min_avg_traded_value_cr)
    if is_restricted or restriction_status == "RESTRICTED":
        g3_detail = "Stock on ASM/GSM/T2T list"
    elif restriction_status == "UNKNOWN":
        g3_detail = "ASM/GSM list unreachable (fail closed)"
    elif avg_traded_value_cr < eff.min_avg_traded_value_cr:
        g3_detail = f"20D avg traded value ₹{avg_traded_value_cr:.1f} Cr < ₹{eff.min_avg_traded_value_cr:.1f} Cr"
    else:
        g3_detail = f"Clean & liquid (₹{avg_traded_value_cr:.1f} Cr/day)"
    results.append(GateRuleResult(id="G3", name="Clean & liquid", passed=g3_ok, detail=g3_detail))

    # G4: Position size & cost <= 1% of trade value
    max_allowed_val = nav_inr * min(eff.autopilot_max_position_pct, eff.max_position_pct)
    est_cost_pct = eff.round_trip_cost_bps / 100.0
    g4_ok = (
        levels.qty >= 1
        and levels.position_value_inr <= max_allowed_val + levels.entry_high
        and est_cost_pct <= 1.0
    )
    results.append(GateRuleResult(
        id="G4",
        name="Size & cost cap",
        passed=g4_ok,
        detail=f"{levels.qty} sh (₹{levels.position_value_inr:,.0f}, {levels.sizing_note})"
        if g4_ok else f"Qty={levels.qty}, val=₹{levels.position_value_inr:,.0f}, cost={est_cost_pct:.2f}%",
    ))

    # G5: Open positions < max and cash covers outlay + charges
    est_outlay = levels.position_value_inr * (1.0 + eff.round_trip_cost_bps / 10_000)
    g5_ok = (open_positions_count < eff.max_open_positions) and (cash_inr >= est_outlay) and (levels.qty >= 1)
    results.append(GateRuleResult(
        id="G5",
        name="Slots & cash",
        passed=g5_ok,
        detail=f"{open_positions_count}/{eff.max_open_positions} slots, cash ₹{cash_inr:,.0f}"
        if g5_ok else f"Slots {open_positions_count}/{eff.max_open_positions} or cash ₹{cash_inr:,.0f} < ₹{est_outlay:,.0f}",
    ))

    # G6: Net R:R to Target 1 >= min_rr
    g6_ok = levels.net_rr >= eff.min_rr
    results.append(GateRuleResult(
        id="G6",
        name="Net R:R >= min",
        passed=g6_ok,
        detail=f"Net R:R {levels.net_rr:.2f} >= {eff.min_rr:.2f}",
    ))

    # G7: Stop distance sensible for horizon
    max_stop_pct = eff.max_stop_pct * 100.0
    g7_ok = 0 < levels.stop_distance_pct <= max_stop_pct
    results.append(GateRuleResult(
        id="G7",
        name="Horizon stop distance",
        passed=g7_ok,
        detail=f"Stop {levels.stop_distance_pct:.1f}% <= {max_stop_pct:.0f}% ({eff.horizon})",
    ))

    # G8: Scorecard total >= min_score
    g8_ok = scorecard_total >= eff.min_score
    results.append(GateRuleResult(
        id="G8",
        name="Scorecard threshold",
        passed=g8_ok,
        detail=f"Score {scorecard_total:.2f}/5 >= {eff.min_score:.2f}",
    ))

    # G9: Agent agreement
    all_buy = len(pm_samples) >= 3 and all(s == "BUY" for s in pm_samples)
    supportive_count = sum([
        _is_news_supportive(news_output),
        _is_tech_supportive(technical_output),
        _is_fund_supportive(fundamentals_output),
    ])
    winner = str(bull_bear_output.get("debate_winner", "DRAW")).upper()
    g9_ok = all_buy and supportive_count >= 2 and winner != "BEAR"
    results.append(GateRuleResult(
        id="G9",
        name="Agent agreement",
        passed=g9_ok,
        detail=f"PM={pm_samples}, supportive={supportive_count}/3, debate={winner}",
    ))

    # G10: Corporate event window (fail closed if unreadable and policy == block)
    if event_check is None:
        g10_ok = eff.event_unknown_policy != "block"
        g10_detail = "Event calendar not checked (fail closed)" if not g10_ok else "Event calendar skipped"
    elif not event_check.calendar_readable:
        g10_ok = eff.event_unknown_policy != "block"
        g10_detail = f"Calendar unreadable ({event_check.event_detail})"
    elif event_check.has_upcoming_event:
        g10_ok = False
        g10_detail = f"Blocked by upcoming event: {event_check.event_detail}"
    else:
        g10_ok = True
        g10_detail = "No results/ex-date/board meeting in window"
    results.append(GateRuleResult(id="G10", name="Event window", passed=g10_ok, detail=g10_detail))

    # G11: Data fresh & not circuit-locked
    g11_ok = data_is_fresh and (not is_circuit_locked)
    results.append(GateRuleResult(
        id="G11",
        name="Fresh data & no circuit lock",
        passed=g11_ok,
        detail="Fresh EOD bar, not circuit-locked" if g11_ok else "Stale data or circuit-locked",
    ))

    # G12: Daily order limits (<= 2 entries/day, 1/sector, no 3-day re-entry after stop-out)
    g12_ok = (
        new_entries_today < 2
        and (sector not in sectors_today)
        and (not recently_stopped_out)
    )
    results.append(GateRuleResult(
        id="G12",
        name="Daily & sector limits",
        passed=g12_ok,
        detail=f"Entries={new_entries_today}/2, sector_used={sector in sectors_today}, stopped_3d={recently_stopped_out}",
    ))

    # G13: Weekly loss brake
    max_weekly_loss_pct = eff.weekly_loss_brake * 100.0
    g13_ok = weekly_return_pct > -max_weekly_loss_pct
    results.append(GateRuleResult(
        id="G13",
        name="Weekly loss brake",
        passed=g13_ok,
        detail=f"Week return {weekly_return_pct:+.2f}% > -{max_weekly_loss_pct:.1f}%",
    ))

    # G14: Daily LLM budget
    g14_ok = daily_llm_cost_usd < eff.daily_llm_budget_usd
    results.append(GateRuleResult(
        id="G14",
        name="LLM daily budget",
        passed=g14_ok,
        detail=f"Cost ${daily_llm_cost_usd:.3f} < ${eff.daily_llm_budget_usd:.2f}",
    ))

    failing = [r.id for r in results if not r.passed]
    outcome = "QUEUED" if not failing else "SKIPPED"

    return GateResult(
        symbol=symbol,
        date=run_date,
        outcome=outcome,
        rules=results,
        failing_rules=failing,
    )


def rank_and_select_candidates(
    passed_items: list[dict[str, Any]],
    free_slots: int,
    remaining_daily_entries: int = 2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Rank gate-passing candidates by (score, net_rr) descending and select up to
    min(free_slots, remaining_daily_entries) with at most 1 per sector.

    Returns (selected, overflow_skipped_no_slot).
    """
    ranked = sorted(
        passed_items,
        key=lambda x: (float(x.get("score", 0.0)), float(x.get("net_rr", 0.0))),
        reverse=True,
    )
    cap = max(0, min(free_slots, remaining_daily_entries))
    selected: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    used_sectors: set[str] = set()

    for item in ranked:
        sector = str(item.get("sector", "Unknown"))
        if len(selected) < cap and sector not in used_sectors:
            selected.append(item)
            used_sectors.add(sector)
        else:
            overflow.append(item)

    return selected, overflow
