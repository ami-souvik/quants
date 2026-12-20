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
class GateEvaluation:
    """Structured diagnostic record for a single gate rule (G1..G14)."""

    gate_id: str
    gate_name: str
    status: str                      # "PASS" | "FAIL" | "UNKNOWN"
    observed: dict[str, Any] = field(default_factory=dict)
    threshold: dict[str, Any] = field(default_factory=dict)
    inputs: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    value: float | None = None
    threshold_num: float | None = None
    cause: str = "strategy"          # "strategy" | "data"

    def as_dict(self, *, symbol: str = "", date: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {
            "gate_id": self.gate_id,
            "gate_name": self.gate_name,
            "status": self.status,
            "observed": self.observed,
            "threshold": self.threshold,
            "inputs": self.inputs,
            "reason": self.reason,
            "value": self.value,
            "threshold_num": self.threshold_num,
            "cause": self.cause,
        }
        if symbol:
            payload["symbol"] = symbol
        if date:
            payload["date"] = date
        return payload


def _extract_numeric_pair(ev: GateEvaluation) -> tuple[float | None, float | None]:
    """Extract canonical numeric (value, threshold_num) for rules that have one."""
    obs = ev.observed or {}
    thr = ev.threshold or {}
    gid = ev.gate_id
    if gid == "G3":
        return (_safe_float(obs.get("avg_traded_value_cr")), _safe_float(thr.get("min_avg_traded_value_cr")))
    if gid == "G4":
        return (_safe_float(obs.get("position_value_inr")), _safe_float(thr.get("max_allowed_value_inr")))
    if gid == "G5":
        return (_safe_float(obs.get("open_positions")), _safe_float(thr.get("max_open_positions")))
    if gid == "G6":
        return (_safe_float(obs.get("net_rr")), _safe_float(thr.get("min_rr")))
    if gid == "G7":
        return (_safe_float(obs.get("stop_distance_pct")), _safe_float(thr.get("max_stop_pct")))
    if gid == "G8":
        return (_safe_float(obs.get("weighted_total")), _safe_float(thr.get("min_score")))
    if gid == "G9":
        return (_safe_float(obs.get("buy_votes")), _safe_float(thr.get("min_samples")))
    if gid == "G12":
        return (_safe_float(obs.get("new_entries_today")), _safe_float(thr.get("max_entries_per_day")))
    if gid == "G13":
        return (_safe_float(obs.get("weekly_return_pct")), _safe_float(thr.get("min_weekly_return_pct_exclusive")))
    if gid == "G14":
        return (_safe_float(obs.get("daily_llm_cost_usd")), _safe_float(thr.get("daily_llm_budget_usd")))
    return (None, None)


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return round(float(val), 4)
    except (TypeError, ValueError):
        return None


def _classify_cause(ev: GateEvaluation) -> str:
    """Classify a gate evaluation failure as 'data' (plumbing/UNKNOWN/stale) or 'strategy'."""
    if ev.status == "UNKNOWN":
        return "data"
    obs = ev.observed or {}
    if ev.gate_id == "G3" and obs.get("restriction_status") == "UNKNOWN":
        return "data"
    if ev.gate_id == "G10" and not obs.get("calendar_readable", True):
        return "data"
    if ev.gate_id == "G11" and not obs.get("data_is_fresh", True):
        return "data"
    reason_l = (ev.reason or "").lower()
    if any(tok in reason_l for tok in ("unknown", "unreachable", "unreadable", "stale", "unavailable")):
        return "data"
    return "strategy"


@dataclass
class GateResult:
    symbol: str
    date: str
    outcome: str                     # "QUEUED" | "SKIPPED"
    rules: list[GateRuleResult] = field(default_factory=list)
    failing_rules: list[str] = field(default_factory=list)
    evaluations: list[GateEvaluation] = field(default_factory=list)
    levels: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.outcome == "QUEUED"

    def structured_rules(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ev in self.evaluations:
            out.append({
                "id": ev.gate_id,
                "name": ev.gate_name,
                "passed": ev.status == "PASS",
                "status": ev.status,
                "value": ev.value,
                "threshold": ev.threshold_num,
                "cause": ev.cause,
                "detail": ev.reason,
            })
        return out

    def rule_causes(self) -> dict[str, str]:
        return {
            ev.gate_id: ev.cause
            for ev in self.evaluations
            if ev.status != "PASS"
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "date": self.date,
            "outcome": self.outcome,
            "rules": [r.as_dict() for r in self.rules],
            "failing_rules": self.failing_rules,
            "levels": self.levels,
            "structured_rules": self.structured_rules(),
            "rule_causes": self.rule_causes(),
        }


def _is_news_supportive(news: dict[str, Any]) -> bool:
    label = str(news.get("sentiment_label", "")).upper()
    return label in ("BULLISH", "SLIGHTLY_BULLISH")


def _is_tech_supportive(tech: dict[str, Any]) -> bool:
    return str(tech.get("technical_signal", "")).upper() == "BUY"


def _is_fund_supportive(fund: dict[str, Any]) -> bool:
    return str(fund.get("fundamental_bias", "")).upper() == "BULLISH"


def _finalize_eval(ev: GateEvaluation) -> GateEvaluation:
    val, thr_num = _extract_numeric_pair(ev)
    ev.value = val
    ev.threshold_num = thr_num
    ev.cause = _classify_cause(ev)
    return ev


def evaluate_g3_clean_liquid(
    *,
    symbol: str,
    eff: EffectiveRules,
    is_restricted: bool = False,
    restriction_status: str = "CLEAR",
    avg_traded_value_cr: float = 0.0,
    restriction_meta: dict[str, Any] | None = None,
) -> tuple[GateRuleResult, GateEvaluation]:
    """Pure deterministic check for G3: Not ASM/GSM/T2T (UNKNOWN fails closed) & liquid."""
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
    rule_res = GateRuleResult(id="G3", name="Clean & liquid", passed=g3_ok, detail=g3_detail)

    rmeta = restriction_meta or {}
    if restriction_status == "UNKNOWN" or (avg_traded_value_cr <= 0 and rmeta.get("liquidity_missing")):
        g3_status = "UNKNOWN"
    else:
        g3_status = "PASS" if g3_ok else "FAIL"
    g3_err = rmeta.get("error") or ("Liquidity bars unavailable" if rmeta.get("liquidity_missing") else None)
    g3_reason = g3_detail
    if g3_status == "UNKNOWN" and g3_err and g3_err not in g3_reason:
        g3_reason = f"{g3_reason} ({g3_err})"

    ev = _finalize_eval(GateEvaluation(
        gate_id="G3",
        gate_name=rule_res.name,
        status=g3_status,
        observed={
            "restriction_status": restriction_status,
            "is_restricted": bool(is_restricted),
            "series": rmeta.get("series", "EQ"),
            "avg_traded_value_cr": round(avg_traded_value_cr, 4),
            "source": rmeta.get("source", "nse_surveillance_api"),
            "error": g3_err,
        },
        threshold={
            "allowed_restriction_status": "CLEAR",
            "min_avg_traded_value_cr": eff.min_avg_traded_value_cr,
        },
        inputs={"symbol": symbol, "series": rmeta.get("series", "EQ")},
        reason=g3_reason,
    ))
    return rule_res, ev


def evaluate_g6_net_rr(
    *,
    eff: EffectiveRules,
    levels: LevelsResult,
) -> tuple[GateRuleResult, GateEvaluation]:
    """Pure deterministic check for G6: Net R:R to Target 1 >= min_rr."""
    g6_ok = levels.net_rr >= eff.min_rr
    g6_detail = f"Net R:R {levels.net_rr:.2f} {'>=' if g6_ok else '<'} {eff.min_rr:.2f}"
    rule_res = GateRuleResult(id="G6", name="Net R:R >= min", passed=g6_ok, detail=g6_detail)

    lv_det = levels.details or {}
    stop_dist = float(lv_det.get("stop_distance", round(max(0.0, levels.entry_high - levels.stop_loss), 4)))
    cost_entry = float(lv_det.get("cost_entry_component", round(levels.entry_high * (eff.round_trip_cost_bps / 10_000), 4)))
    cost_exit = float(lv_det.get("cost_exit_slippage_component", round(levels.target1 * (3.0 / 10_000), 4)))
    cost_ps = float(lv_det.get("cost_per_share", round(cost_entry + cost_exit, 4)))
    gross_rew = float(lv_det.get("gross_reward", round(max(0.0, levels.target1 - levels.entry_high), 4)))
    net_rew = float(lv_det.get("net_reward", round(max(0.0, gross_rew - cost_ps), 4)))
    net_rsk = float(lv_det.get("net_risk", round(stop_dist + cost_ps, 4)))
    target_method = str(lv_det.get("target_method", "unknown"))
    resistances_considered = list(lv_det.get("resistances_considered", []))

    levels_missing = levels.entry_high <= 0
    g6_status = "UNKNOWN" if levels_missing else ("PASS" if g6_ok else "FAIL")
    g6_cmp = ">=" if g6_ok else "<"
    g6_reason = (
        "Price bars unavailable to compute levels"
        if levels_missing
        else f"Net R:R {levels.net_rr:.2f} {g6_cmp} {eff.min_rr:.2f} (method={target_method})"
    )

    ev = _finalize_eval(GateEvaluation(
        gate_id="G6",
        gate_name=rule_res.name,
        status=g6_status,
        observed={
            "entry_low": levels.entry_low,
            "entry_high": levels.entry_high,
            "stop_loss": levels.stop_loss,
            "stop_distance": stop_dist,
            "stop_pct": levels.stop_distance_pct,
            "target1": levels.target1,
            "target2": levels.target2,
            "target_method": target_method,
            "resistances_considered": resistances_considered,
            "gross_rr": levels.gross_rr,
            "gross_reward": gross_rew,
            "cost_per_share": cost_ps,
            "cost_components": {
                "entry_round_trip_cost": cost_entry,
                "exit_slippage_cost": cost_exit,
            },
            "net_reward": net_rew,
            "net_risk": net_rsk,
            "net_rr": levels.net_rr,
        },
        threshold={"min_rr": eff.min_rr},
        inputs={
            "round_trip_cost_bps": eff.round_trip_cost_bps,
            "exit_slippage_bps": 3.0,
            "atr_14": lv_det.get("atr_14"),
            "nearest_support": lv_det.get("nearest_support"),
        },
        reason=g6_reason,
    ))
    return rule_res, ev


def evaluate_g7_stop_distance(
    *,
    eff: EffectiveRules,
    levels: LevelsResult,
) -> tuple[GateRuleResult, GateEvaluation]:
    """Pure deterministic check for G7: Stop distance sensible for horizon."""
    max_stop_pct = eff.max_stop_pct * 100.0
    g7_ok = 0 < levels.stop_distance_pct <= max_stop_pct
    if levels.stop_distance_pct <= 0:
        g7_detail = f"Stop {levels.stop_distance_pct:.1f}% invalid (must be > 0% and <= {max_stop_pct:.0f}%, {eff.horizon})"
    else:
        g7_detail = f"Stop {levels.stop_distance_pct:.1f}% {'<=' if g7_ok else '>'} {max_stop_pct:.0f}% ({eff.horizon})"
    rule_res = GateRuleResult(id="G7", name="Horizon stop distance", passed=g7_ok, detail=g7_detail)

    levels_missing = levels.entry_high <= 0
    g7_status = "UNKNOWN" if (levels_missing or levels.stop_distance_pct <= 0) else ("PASS" if g7_ok else "FAIL")
    g7_reason = (
        "Price bars unavailable to compute stop distance"
        if levels_missing
        else f"{g7_detail} [{eff.stop_method}]"
    )
    ev = _finalize_eval(GateEvaluation(
        gate_id="G7",
        gate_name=rule_res.name,
        status=g7_status,
        observed={"stop_distance_pct": levels.stop_distance_pct, "horizon": eff.horizon},
        threshold={"min_stop_pct_exclusive": 0.0, "max_stop_pct": round(max_stop_pct, 2)},
        inputs={
            "entry_high": levels.entry_high,
            "stop_loss": levels.stop_loss,
            "stop_method": eff.stop_method,
        },
        reason=g7_reason,
    ))
    return rule_res, ev


def evaluate_g10_event_window(
    *,
    eff: EffectiveRules,
    event_check: EventCheckResult | None,
) -> tuple[GateRuleResult, GateEvaluation]:
    """Pure deterministic check for G10: Corporate event window."""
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
    rule_res = GateRuleResult(id="G10", name="Event window", passed=g10_ok, detail=g10_detail)

    is_unknown_cal = (event_check is None) or (not event_check.calendar_readable)
    g10_status = "UNKNOWN" if is_unknown_cal else ("PASS" if g10_ok else "FAIL")
    ev = _finalize_eval(GateEvaluation(
        gate_id="G10",
        gate_name=rule_res.name,
        status=g10_status,
        observed={
            "calendar_readable": bool(event_check.calendar_readable) if event_check else False,
            "has_upcoming_event": bool(event_check.has_upcoming_event) if event_check else False,
            "events_found": list(getattr(event_check, "events_found", [])) if event_check else [],
            "event_detail": event_check.event_detail if event_check else "not_checked",
            "source": getattr(event_check, "source", "") if event_check else "",
            "error": getattr(event_check, "error", "") if event_check else "event_check is None",
        },
        threshold={
            "event_window_days": eff.event_window_days,
            "event_unknown_policy": eff.event_unknown_policy,
        },
        inputs={
            "policy_applied": eff.event_unknown_policy if is_unknown_cal else "standard_window_check",
        },
        reason=g10_detail,
    ))
    return rule_res, ev


def evaluate_g11_fresh_not_locked(
    *,
    run_date: str,
    data_is_fresh: bool = True,
    is_circuit_locked: bool = False,
    latest_bar_date: str = "",
) -> tuple[GateRuleResult, GateEvaluation]:
    """Pure deterministic check for G11: Data fresh & not circuit-locked."""
    g11_ok = data_is_fresh and (not is_circuit_locked)
    g11_detail = "Fresh EOD bar, not circuit-locked" if g11_ok else "Stale data or circuit-locked"
    rule_res = GateRuleResult(id="G11", name="Fresh data & no circuit lock", passed=g11_ok, detail=g11_detail)

    ev = _finalize_eval(GateEvaluation(
        gate_id="G11",
        gate_name=rule_res.name,
        status="PASS" if g11_ok else "FAIL",
        observed={
            "data_is_fresh": data_is_fresh,
            "is_circuit_locked": is_circuit_locked,
            "latest_bar_date": latest_bar_date,
        },
        threshold={"require_fresh_data": True, "require_not_circuit_locked": True},
        inputs={"run_date": run_date},
        reason=g11_detail,
    ))
    return rule_res, ev


def evaluate_deterministic_gates(
    *,
    symbol: str,
    run_date: str,
    rules: EffectiveRules | None = None,
    levels: LevelsResult,
    avg_traded_value_cr: float = 0.0,
    is_restricted: bool = False,
    restriction_status: str = "CLEAR",
    restriction_meta: dict[str, Any] | None = None,
    event_check: EventCheckResult | None = None,
    data_is_fresh: bool = True,
    is_circuit_locked: bool = False,
    latest_bar_date: str = "",
    include_external: bool = True,
) -> GateResult:
    """
    Evaluate deterministic (non-LLM, non-portfolio-state) gates: G3, G6, G7, G10, G11.

    When `include_external=False` (e.g. historical replay where ASM/events are not
    point-in-time), G3 still enforces the liquidity threshold with `restriction_status="CLEAR"`
    and G10 is omitted from pass/fail enforcement.
    """
    eff = rules or get_effective_rules()
    rule_results: list[GateRuleResult] = []
    evaluations: list[GateEvaluation] = []

    g6_r, g6_e = evaluate_g6_net_rr(eff=eff, levels=levels)
    g7_r, g7_e = evaluate_g7_stop_distance(eff=eff, levels=levels)
    g3_r, g3_e = evaluate_g3_clean_liquid(
        symbol=symbol,
        eff=eff,
        is_restricted=is_restricted if include_external else False,
        restriction_status=restriction_status if include_external else "CLEAR",
        avg_traded_value_cr=avg_traded_value_cr,
        restriction_meta=restriction_meta if include_external else {"source": "skipped_replay"},
    )
    g11_r, g11_e = evaluate_g11_fresh_not_locked(
        run_date=run_date,
        data_is_fresh=data_is_fresh,
        is_circuit_locked=is_circuit_locked,
        latest_bar_date=latest_bar_date,
    )

    for rr, ev in ((g3_r, g3_e), (g6_r, g6_e), (g7_r, g7_e)):
        rule_results.append(rr)
        evaluations.append(ev)
    if include_external:
        g10_r, g10_e = evaluate_g10_event_window(eff=eff, event_check=event_check)
        rule_results.append(g10_r)
        evaluations.append(g10_e)
    rule_results.append(g11_r)
    evaluations.append(g11_e)

    failing = [r.id for r in rule_results if not r.passed]
    return GateResult(
        symbol=symbol,
        date=run_date,
        outcome="QUEUED" if not failing else "SKIPPED",
        rules=rule_results,
        failing_rules=failing,
        evaluations=evaluations,
        levels={
            "entry_low": levels.entry_low,
            "entry_high": levels.entry_high,
            "stop_loss": levels.stop_loss,
            "target1": levels.target1,
            "target2": levels.target2,
            "qty": levels.qty,
            "net_rr": levels.net_rr,
            "gross_rr": levels.gross_rr,
            "stop_distance_pct": levels.stop_distance_pct,
            "target_method": str((levels.details or {}).get("target_method", "unknown")),
        },
    )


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
    # Optional diagnostic inputs (never alter gate pass/fail decisions)
    scorecard_output: dict[str, Any] | None = None,
    pm_sample_details: list[dict[str, Any]] | None = None,
    restriction_meta: dict[str, Any] | None = None,
    circuit_breaker_meta: dict[str, Any] | None = None,
    latest_bar_date: str = "",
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
    g3_rule, g3_eval = evaluate_g3_clean_liquid(
        symbol=symbol,
        eff=eff,
        is_restricted=is_restricted,
        restriction_status=restriction_status,
        avg_traded_value_cr=avg_traded_value_cr,
        restriction_meta=restriction_meta,
    )
    results.append(g3_rule)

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
    g6_rule, g6_eval = evaluate_g6_net_rr(eff=eff, levels=levels)
    results.append(g6_rule)

    # G7: Stop distance sensible for horizon
    max_stop_pct = eff.max_stop_pct * 100.0
    g7_rule, g7_eval = evaluate_g7_stop_distance(eff=eff, levels=levels)
    results.append(g7_rule)

    # G8: Scorecard total >= min_score
    g8_ok = scorecard_total >= eff.min_score
    results.append(GateRuleResult(
        id="G8",
        name="Scorecard threshold",
        passed=g8_ok,
        detail=f"Score {scorecard_total:.2f}/5 {'>=' if g8_ok else '<'} {eff.min_score:.2f}",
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
    g10_rule, g10_eval = evaluate_g10_event_window(eff=eff, event_check=event_check)
    results.append(g10_rule)

    # G11: Data fresh & not circuit-locked
    g11_rule, g11_eval = evaluate_g11_fresh_not_locked(
        run_date=run_date,
        data_is_fresh=data_is_fresh,
        is_circuit_locked=is_circuit_locked,
        latest_bar_date=latest_bar_date,
    )
    results.append(g11_rule)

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
        detail=f"Week return {weekly_return_pct:+.2f}% {'>' if g13_ok else '<='} -{max_weekly_loss_pct:.1f}%",
    ))

    # G14: Daily LLM budget
    g14_ok = daily_llm_cost_usd < eff.daily_llm_budget_usd
    results.append(GateRuleResult(
        id="G14",
        name="LLM daily budget",
        passed=g14_ok,
        detail=f"Cost ${daily_llm_cost_usd:.3f} {'<' if g14_ok else '>='} ${eff.daily_llm_budget_usd:.2f}",
    ))

    failing = [r.id for r in results if not r.passed]
    outcome = "QUEUED" if not failing else "SKIPPED"

    evaluations = _build_gate_evaluations(
        results=results,
        symbol=symbol,
        sector=sector,
        run_date=run_date,
        eff=eff,
        levels=levels,
        scorecard_total=scorecard_total,
        scorecard_output=scorecard_output,
        pm_samples=pm_samples,
        pm_sample_details=pm_sample_details,
        news_output=news_output,
        technical_output=technical_output,
        fundamentals_output=fundamentals_output,
        bull_bear_output=bull_bear_output,
        nav_inr=nav_inr,
        cash_inr=cash_inr,
        open_positions_count=open_positions_count,
        circuit_breaker_buy_blocked=circuit_breaker_buy_blocked,
        circuit_breaker_reason=circuit_breaker_reason,
        circuit_breaker_meta=circuit_breaker_meta,
        is_restricted=is_restricted,
        restriction_status=restriction_status,
        restriction_meta=restriction_meta,
        avg_traded_value_cr=avg_traded_value_cr,
        event_check=event_check,
        data_is_fresh=data_is_fresh,
        is_circuit_locked=is_circuit_locked,
        latest_bar_date=latest_bar_date,
        new_entries_today=new_entries_today,
        sectors_today=sectors_today,
        recently_stopped_out=recently_stopped_out,
        weekly_return_pct=weekly_return_pct,
        daily_llm_cost_usd=daily_llm_cost_usd,
        max_allowed_val=max_allowed_val,
        est_cost_pct=est_cost_pct,
        est_outlay=est_outlay,
        max_stop_pct=max_stop_pct,
        supportive_count=supportive_count,
        winner=winner,
        max_weekly_loss_pct=max_weekly_loss_pct,
    )

    det_eval_map = {
        ev.gate_id: ev
        for ev in (g3_eval, g6_eval, g7_eval, g10_eval, g11_eval)
    }
    for i, ev in enumerate(evaluations):
        if ev.gate_id in det_eval_map:
            evaluations[i] = det_eval_map[ev.gate_id]
        else:
            _finalize_eval(ev)

    return GateResult(
        symbol=symbol,
        date=run_date,
        outcome=outcome,
        rules=results,
        failing_rules=failing,
        evaluations=evaluations,
        levels={
            "entry_low": levels.entry_low,
            "entry_high": levels.entry_high,
            "stop_loss": levels.stop_loss,
            "target1": levels.target1,
            "target2": levels.target2,
            "qty": levels.qty,
            "net_rr": levels.net_rr,
            "gross_rr": levels.gross_rr,
            "stop_distance_pct": levels.stop_distance_pct,
            "position_value_inr": levels.position_value_inr,
            "horizon_days": eff.max_horizon_days,
            "sector": sector,
            "avg_traded_value_cr": round(avg_traded_value_cr, 4),
            "score": round(scorecard_total, 4),
        },
    )


def _build_gate_evaluations(
    *,
    results: list[GateRuleResult],
    symbol: str,
    sector: str,
    run_date: str,
    eff: EffectiveRules,
    levels: LevelsResult,
    scorecard_total: float,
    scorecard_output: dict[str, Any] | None,
    pm_samples: list[str],
    pm_sample_details: list[dict[str, Any]] | None,
    news_output: dict[str, Any],
    technical_output: dict[str, Any],
    fundamentals_output: dict[str, Any],
    bull_bear_output: dict[str, Any],
    nav_inr: float,
    cash_inr: float,
    open_positions_count: int,
    circuit_breaker_buy_blocked: bool,
    circuit_breaker_reason: str,
    circuit_breaker_meta: dict[str, Any] | None,
    is_restricted: bool,
    restriction_status: str,
    restriction_meta: dict[str, Any] | None,
    avg_traded_value_cr: float,
    event_check: EventCheckResult | None,
    data_is_fresh: bool,
    is_circuit_locked: bool,
    latest_bar_date: str,
    new_entries_today: int,
    sectors_today: set[str],
    recently_stopped_out: bool,
    weekly_return_pct: float,
    daily_llm_cost_usd: float,
    max_allowed_val: float,
    est_cost_pct: float,
    est_outlay: float,
    max_stop_pct: float,
    supportive_count: int,
    winner: str,
    max_weekly_loss_pct: float,
) -> list[GateEvaluation]:
    """Build full diagnostic evaluations for G1..G14 without short-circuiting."""
    by_id = {r.id: r for r in results}
    rmeta = restriction_meta or {}
    cb_meta = circuit_breaker_meta or {}
    lv_det = levels.details or {}

    def _rule_status(gid: str) -> str:
        return "PASS" if by_id[gid].passed else "FAIL"

    # G3 status & metadata
    if restriction_status == "UNKNOWN" or (avg_traded_value_cr <= 0 and rmeta.get("liquidity_missing")):
        g3_status = "UNKNOWN"
    else:
        g3_status = _rule_status("G3")
    g3_err = rmeta.get("error") or ("Liquidity bars unavailable" if rmeta.get("liquidity_missing") else None)
    g3_reason = by_id["G3"].detail
    if g3_status == "UNKNOWN" and g3_err and g3_err not in g3_reason:
        g3_reason = f"{g3_reason} ({g3_err})"

    # G6 breakdown
    stop_dist = float(lv_det.get("stop_distance", round(max(0.0, levels.entry_high - levels.stop_loss), 4)))
    cost_entry = float(lv_det.get("cost_entry_component", round(levels.entry_high * (eff.round_trip_cost_bps / 10_000), 4)))
    cost_exit = float(lv_det.get("cost_exit_slippage_component", round(levels.target1 * (3.0 / 10_000), 4)))
    cost_ps = float(lv_det.get("cost_per_share", round(cost_entry + cost_exit, 4)))
    gross_rew = float(lv_det.get("gross_reward", round(max(0.0, levels.target1 - levels.entry_high), 4)))
    net_rew = float(lv_det.get("net_reward", round(max(0.0, gross_rew - cost_ps), 4)))
    net_rsk = float(lv_det.get("net_risk", round(stop_dist + cost_ps, 4)))
    target_method = str(lv_det.get("target_method", "unknown"))
    resistances_considered = list(lv_det.get("resistances_considered", []))

    levels_missing = levels.entry_high <= 0
    g6_status = "UNKNOWN" if levels_missing else _rule_status("G6")
    g6_cmp = ">=" if by_id["G6"].passed else "<"
    g6_reason = (
        "Price bars unavailable to compute levels"
        if levels_missing
        else f"Net R:R {levels.net_rr:.2f} {g6_cmp} {eff.min_rr:.2f} (method={target_method})"
    )

    g4_status = "UNKNOWN" if levels_missing else _rule_status("G4")
    g4_reason = (
        "Price bars unavailable to compute position size"
        if levels_missing
        else (
            f"{levels.qty} sh (₹{levels.position_value_inr:,.0f} <= cap ₹{max_allowed_val:,.0f}, "
            f"{levels.sizing_note}, cost={est_cost_pct:.2f}%)"
            if by_id["G4"].passed
            else f"Qty={levels.qty}, val=₹{levels.position_value_inr:,.0f} vs cap ₹{max_allowed_val:,.0f}, cost={est_cost_pct:.2f}%"
        )
    )
    g5_reason = (
        f"{open_positions_count}/{eff.max_open_positions} slots, cash ₹{cash_inr:,.0f} >= outlay ₹{est_outlay:,.0f}"
        if by_id["G5"].passed
        else f"Slots {open_positions_count}/{eff.max_open_positions}, cash ₹{cash_inr:,.0f} vs outlay ₹{est_outlay:,.0f}, qty={levels.qty}"
    )
    g7_status = "UNKNOWN" if (levels_missing or levels.stop_distance_pct <= 0) else _rule_status("G7")
    g7_reason = (
        "Price bars unavailable to compute stop distance"
        if levels_missing
        else f"{by_id['G7'].detail} [{eff.stop_method}]"
    )

    # G8 scorecard breakdown
    sc_criteria = {}
    if isinstance(scorecard_output, dict):
        for k in ("business_quality", "growth", "balance_sheet", "valuation", "technical_setup", "catalyst_context"):
            val = scorecard_output.get(k)
            if isinstance(val, dict) and "score" in val:
                sc_criteria[k] = val.get("score")
    sc_missing = (scorecard_output is not None and len(scorecard_output) == 0)
    g8_status = "UNKNOWN" if sc_missing else _rule_status("G8")
    g8_reason = "Scorecard unavailable (research skipped or failed)" if sc_missing else by_id["G8"].detail

    # G9 PM vote breakdown
    if pm_sample_details:
        sample_list = [
            {
                "decision": str(s.get("decision", "")),
                "confidence": s.get("confidence"),
            }
            for s in pm_sample_details
        ]
    else:
        sample_list = [{"decision": str(s), "confidence": None} for s in pm_samples]
    total_samples = len(pm_samples)
    buy_votes = sum(1 for s in pm_samples if s == "BUY")
    agreement_pct = round((100.0 * buy_votes / total_samples), 2) if total_samples > 0 else 0.0
    confs = [float(s["confidence"]) for s in sample_list if s.get("confidence") is not None]
    avg_conf = round(sum(confs) / len(confs), 4) if confs else None
    g9_status = "UNKNOWN" if total_samples == 0 else _rule_status("G9")
    g9_reason = "PM vote samples unavailable (research skipped or failed)" if total_samples == 0 else by_id["G9"].detail

    # G10 event calendar breakdown
    is_unknown_cal = (event_check is None) or (not event_check.calendar_readable)
    g10_status = "UNKNOWN" if is_unknown_cal else _rule_status("G10")

    return [
        GateEvaluation(
            gate_id="G1",
            gate_name=by_id["G1"].name,
            status=_rule_status("G1"),
            observed={"autopilot_enabled": eff.autopilot_enabled, "paper_trading_mode": eff.paper_trading_mode},
            threshold={"autopilot_enabled": True, "paper_trading_mode": True},
            inputs={"instance_id": eff.instance_id},
            reason=by_id["G1"].detail,
        ),
        GateEvaluation(
            gate_id="G2",
            gate_name=by_id["G2"].name,
            status=_rule_status("G2"),
            observed={
                "buy_blocked": circuit_breaker_buy_blocked,
                "active_breakers": circuit_breaker_reason or "",
                **cb_meta,
            },
            threshold={
                "max_drawdown_pct": round(eff.circuit_breaker_drawdown * 100.0, 2),
                "max_position_pct": round(eff.max_position_pct * 100.0, 2),
                "sector_cap_pct": 40.0,
            },
            inputs={"nav_inr": round(nav_inr, 2), "sector": sector},
            reason=by_id["G2"].detail,
        ),
        GateEvaluation(
            gate_id="G3",
            gate_name=by_id["G3"].name,
            status=g3_status,
            observed={
                "restriction_status": restriction_status,
                "is_restricted": bool(is_restricted),
                "series": rmeta.get("series", "EQ"),
                "avg_traded_value_cr": round(avg_traded_value_cr, 4),
                "source": rmeta.get("source", "nse_surveillance_api"),
                "error": g3_err,
            },
            threshold={
                "allowed_restriction_status": "CLEAR",
                "min_avg_traded_value_cr": eff.min_avg_traded_value_cr,
            },
            inputs={"symbol": symbol, "series": rmeta.get("series", "EQ")},
            reason=g3_reason,
        ),
        GateEvaluation(
            gate_id="G4",
            gate_name=by_id["G4"].name,
            status=g4_status,
            observed={
                "qty": levels.qty,
                "position_value_inr": levels.position_value_inr,
                "est_cost_pct": round(est_cost_pct, 4),
                "sizing_note": levels.sizing_note,
            },
            threshold={
                "min_qty": 1,
                "max_allowed_value_inr": round(max_allowed_val, 2),
                "max_cost_pct": 1.0,
                "autopilot_cap_pct": round(eff.autopilot_max_position_pct * 100.0, 2),
                "hard_cap_pct": round(eff.max_position_pct * 100.0, 2),
            },
            inputs={
                "nav_inr": round(nav_inr, 2),
                "risk_pct": eff.risk_pct,
                "entry_high": levels.entry_high,
                "round_trip_cost_bps": eff.round_trip_cost_bps,
            },
            reason=g4_reason,
        ),
        GateEvaluation(
            gate_id="G5",
            gate_name=by_id["G5"].name,
            status=_rule_status("G5"),
            observed={
                "open_positions": open_positions_count,
                "cash_inr": round(cash_inr, 2),
                "est_outlay_inr": round(est_outlay, 2),
                "qty": levels.qty,
            },
            threshold={"max_open_positions": eff.max_open_positions, "min_qty": 1},
            inputs={
                "position_value_inr": levels.position_value_inr,
                "round_trip_cost_bps": eff.round_trip_cost_bps,
            },
            reason=g5_reason,
        ),
        GateEvaluation(
            gate_id="G6",
            gate_name=by_id["G6"].name,
            status=g6_status,
            observed={
                "entry_low": levels.entry_low,
                "entry_high": levels.entry_high,
                "stop_loss": levels.stop_loss,
                "stop_distance": stop_dist,
                "stop_pct": levels.stop_distance_pct,
                "target1": levels.target1,
                "target2": levels.target2,
                "target_method": target_method,
                "resistances_considered": resistances_considered,
                "gross_rr": levels.gross_rr,
                "gross_reward": gross_rew,
                "cost_per_share": cost_ps,
                "cost_components": {
                    "entry_round_trip_cost": cost_entry,
                    "exit_slippage_cost": cost_exit,
                },
                "net_reward": net_rew,
                "net_risk": net_rsk,
                "net_rr": levels.net_rr,
            },
            threshold={"min_rr": eff.min_rr},
            inputs={
                "round_trip_cost_bps": eff.round_trip_cost_bps,
                "exit_slippage_bps": 3.0,
                "atr_14": lv_det.get("atr_14"),
                "nearest_support": lv_det.get("nearest_support"),
            },
            reason=g6_reason,
        ),
        GateEvaluation(
            gate_id="G7",
            gate_name=by_id["G7"].name,
            status=g7_status,
            observed={"stop_distance_pct": levels.stop_distance_pct, "horizon": eff.horizon},
            threshold={"min_stop_pct_exclusive": 0.0, "max_stop_pct": round(max_stop_pct, 2)},
            inputs={
                "entry_high": levels.entry_high,
                "stop_loss": levels.stop_loss,
                "stop_method": eff.stop_method,
            },
            reason=g7_reason,
        ),
        GateEvaluation(
            gate_id="G8",
            gate_name=by_id["G8"].name,
            status=g8_status,
            observed={
                "weighted_total": scorecard_total,
                "label": (scorecard_output or {}).get("label") if isinstance(scorecard_output, dict) else None,
                "criteria_scores": sc_criteria,
            },
            threshold={"min_score": eff.min_score},
            inputs={
                "weights": {
                    "business_quality": 0.20,
                    "growth": 0.20,
                    "balance_sheet": 0.15,
                    "valuation": 0.20,
                    "technical_setup": 0.15,
                    "catalyst_context": 0.10,
                }
            },
            reason=g8_reason,
        ),
        GateEvaluation(
            gate_id="G9",
            gate_name=by_id["G9"].name,
            status=g9_status,
            observed={
                "samples": sample_list,
                "buy_votes": buy_votes,
                "total_samples": total_samples,
                "agreement_pct": agreement_pct,
                "avg_confidence": avg_conf,
                "supportive_analysts": supportive_count,
                "news_supportive": _is_news_supportive(news_output),
                "tech_supportive": _is_tech_supportive(technical_output),
                "fund_supportive": _is_fund_supportive(fundamentals_output),
                "debate_winner": winner,
            },
            threshold={
                "required_pm_agreement": "3/3 BUY (100%)",
                "min_samples": 3,
                "min_buy_pct": 100.0,
                "min_supportive_analysts": 2,
                "forbidden_debate_winner": "BEAR",
            },
            inputs={
                "news_sentiment": news_output.get("sentiment_label"),
                "technical_signal": technical_output.get("technical_signal"),
                "fundamental_bias": fundamentals_output.get("fundamental_bias"),
                "debate_winner": winner,
            },
            reason=g9_reason,
        ),
        GateEvaluation(
            gate_id="G10",
            gate_name=by_id["G10"].name,
            status=g10_status,
            observed={
                "calendar_readable": bool(event_check.calendar_readable) if event_check else False,
                "has_upcoming_event": bool(event_check.has_upcoming_event) if event_check else False,
                "events_found": list(getattr(event_check, "events_found", [])) if event_check else [],
                "event_detail": event_check.event_detail if event_check else "not_checked",
                "source": getattr(event_check, "source", "") if event_check else "",
                "error": getattr(event_check, "error", "") if event_check else "event_check is None",
            },
            threshold={
                "event_window_days": eff.event_window_days,
                "event_unknown_policy": eff.event_unknown_policy,
            },
            inputs={
                "policy_applied": eff.event_unknown_policy if is_unknown_cal else "standard_window_check",
            },
            reason=by_id["G10"].detail,
        ),
        GateEvaluation(
            gate_id="G11",
            gate_name=by_id["G11"].name,
            status=_rule_status("G11"),
            observed={
                "data_is_fresh": data_is_fresh,
                "is_circuit_locked": is_circuit_locked,
                "latest_bar_date": latest_bar_date,
            },
            threshold={"require_fresh_data": True, "require_not_circuit_locked": True},
            inputs={"run_date": run_date},
            reason=by_id["G11"].detail,
        ),
        GateEvaluation(
            gate_id="G12",
            gate_name=by_id["G12"].name,
            status=_rule_status("G12"),
            observed={
                "new_entries_today": new_entries_today,
                "sector_used_today": sector in sectors_today,
                "recently_stopped_out": recently_stopped_out,
            },
            threshold={
                "max_entries_per_day": 2,
                "max_per_sector": 1,
                "cooldown_days_after_stopout": 3,
            },
            inputs={"sector": sector, "sectors_entered_today": sorted(sectors_today)},
            reason=by_id["G12"].detail,
        ),
        GateEvaluation(
            gate_id="G13",
            gate_name=by_id["G13"].name,
            status=_rule_status("G13"),
            observed={"weekly_return_pct": round(weekly_return_pct, 4)},
            threshold={"min_weekly_return_pct_exclusive": round(-max_weekly_loss_pct, 4)},
            inputs={"weekly_loss_brake_ratio": eff.weekly_loss_brake},
            reason=by_id["G13"].detail,
        ),
        GateEvaluation(
            gate_id="G14",
            gate_name=by_id["G14"].name,
            status=_rule_status("G14"),
            observed={"daily_llm_cost_usd": round(daily_llm_cost_usd, 6)},
            threshold={"daily_llm_budget_usd": eff.daily_llm_budget_usd},
            inputs={"run_date": run_date},
            reason=by_id["G14"].detail,
        ),
    ]


def format_candidate_gate_log(gate_res: GateResult) -> str:
    """Format a compact single-line gate summary for logs."""
    ev_map = {ev.gate_id: ev for ev in gate_res.evaluations}
    parts: list[str] = []

    def _fmt_part(gid: str) -> str:
        ev = ev_map[gid]
        if gid == "G3":
            return f"G3={ev.status}"
        if gid == "G6":
            obs = ev.observed
            thr = ev.threshold
            cmp = ">=" if ev.status == "PASS" else "<"
            return (
                f"G6={ev.status}(net_rr={obs.get('net_rr', 0)}{cmp}{thr.get('min_rr', 2.0)} "
                f"method={obs.get('target_method', 'unknown')})"
            )
        if gid == "G8":
            obs = ev.observed
            thr = ev.threshold
            cmp = ">=" if ev.status == "PASS" else "<"
            return f"G8={ev.status}({obs.get('weighted_total', 0)}{cmp}{thr.get('min_score', 3.5)})"
        if gid == "G9":
            obs = ev.observed
            return f"G9={ev.status}({obs.get('buy_votes', 0)}/{obs.get('total_samples', 0)})"
        return f"{gid}={ev.status}"

    always_show = ("G3", "G6", "G8", "G9")
    for gid in always_show:
        if gid in ev_map:
            parts.append(_fmt_part(gid))
    for ev in gate_res.evaluations:
        if ev.gate_id not in always_show and ev.status != "PASS":
            parts.append(_fmt_part(ev.gate_id))

    return f"[gate][{gate_res.symbol}] " + " ".join(parts)


def compute_gate_funnel_counts(
    *,
    scanned_count: int,
    candidates_count: int,
    researched_count: int,
    buy_proposals_count: int,
    passed_all_gates_count: int,
    queued_count: int,
    gate_results: list[GateResult],
) -> dict[str, Any]:
    """Compute run-level funnel counts plus per-gate PASS/FAIL/UNKNOWN breakdown."""
    per_gate: dict[str, dict[str, int]] = {
        f"G{i}": {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}
        for i in range(1, 15)
    }
    candidates_with_unknown = 0
    unknown_gate_ids: set[str] = set()

    for res in gate_results:
        has_unknown = False
        for ev in res.evaluations:
            bucket = per_gate.setdefault(ev.gate_id, {"PASS": 0, "FAIL": 0, "UNKNOWN": 0})
            if ev.status in bucket:
                bucket[ev.status] += 1
            if ev.status == "UNKNOWN":
                has_unknown = True
                unknown_gate_ids.add(ev.gate_id)
        if has_unknown:
            candidates_with_unknown += 1

    return {
        "scanned": scanned_count,
        "candidates": candidates_count,
        "researched": researched_count,
        "buy_proposals": buy_proposals_count,
        "passed_all_gates": passed_all_gates_count,
        "queued": queued_count,
        "gated_candidates": len(gate_results),
        "candidates_with_unknown": candidates_with_unknown,
        "unknown_gates": sorted(unknown_gate_ids),
        "per_gate": per_gate,
    }


def format_funnel_summary(funnel: dict[str, Any]) -> str:
    """Format the per-run funnel and per-gate FAIL/UNKNOWN summary line."""
    per_gate = funnel.get("per_gate", {})
    gate_parts = [
        f"{gid}:F={counts.get('FAIL', 0)}/U={counts.get('UNKNOWN', 0)}"
        for gid, counts in per_gate.items()
        if counts.get("FAIL", 0) > 0 or counts.get("UNKNOWN", 0) > 0
    ]
    gate_str = " ".join(gate_parts) if gate_parts else "none"
    return (
        "[gate][funnel] "
        f"scanned={funnel.get('scanned', 0)} "
        f"candidates={funnel.get('candidates', 0)} "
        f"researched={funnel.get('researched', 0)} "
        f"buy_proposals={funnel.get('buy_proposals', 0)} "
        f"passed_all={funnel.get('passed_all_gates', 0)} "
        f"queued={funnel.get('queued', 0)} | "
        f"gate_issues=[{gate_str}]"
    )


def rank_and_select_candidates(
    passed_items: list[dict[str, Any]],
    free_slots: int,
    remaining_daily_entries: int = 2,
    blocked_sectors: set[str] | None = None,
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
    used_sectors: set[str] = set(blocked_sectors or ())

    for item in ranked:
        sector = str(item.get("sector", "Unknown"))
        if len(selected) < cap and sector not in used_sectors:
            selected.append(item)
            used_sectors.add(sector)
        else:
            overflow.append(item)

    return selected, overflow
