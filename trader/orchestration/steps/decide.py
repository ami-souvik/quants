"""
Purpose: Step 5 — compute deterministic levels/sizing, evaluate 14-rule gate, and queue orders.
Reads: Step 4 research outputs, ledger, corporate events, restriction status.
Writes: gate_results (for every candidate), pending_orders (QUEUED for selected survivors).
Emits: none.
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md, docs/04-autopilot-gate.md
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from trader.autopilot.gate import evaluate_autopilot_gate, rank_and_select_candidates
from trader.config.rules import EffectiveRules
from trader.discovery.calendar import EventCheckResult
from trader.discovery.scanner import Candidate
from trader.ledger.paper_trade import PaperTradingLedger
from trader.levels.calculator import compute_levels_and_size

logger = logging.getLogger(__name__)


@dataclass
class DecideStepResult:
    selected_orders: list[dict[str, Any]] = field(default_factory=list)
    watchlist_records: list[dict[str, Any]] = field(default_factory=list)
    research_records: list[dict[str, Any]] = field(default_factory=list)


def run_decide_step(
    *,
    trade_date: str,
    rules: EffectiveRules,
    ledger: PaperTradingLedger,
    candidates: list[Candidate],
    ticker_states: dict[str, dict[str, Any]],
    daily_llm_cost_usd: float,
    weekly_return_pct: float,
    stopped_out_dates: dict[str, str],
    db: Any,
    event_check_fn: Callable[[str], EventCheckResult],
    restriction_status_fn: Callable[[str], str],
) -> DecideStepResult:
    """
    Compute deterministic levels & sizing, evaluate G1..G14, persist gate_results
    for every candidate, and queue top-ranked survivors into pending_orders.
    """
    res = DecideStepResult()
    gate_passing: list[dict[str, Any]] = []
    wl_by_sym: dict[str, dict[str, Any]] = {}

    for cand in candidates:
        ticker = cand.symbol
        state = ticker_states.get(ticker, {})
        mdata = state.get("market_data") or {}
        pm_out = state.get("pm_output") or {}
        sc_out = state.get("scorecard_output") or {}
        bars = mdata.get("bars", [])

        snap = state.get("portfolio_snapshot") or ledger.portfolio_snapshot()
        levels = compute_levels_and_size(
            bars=bars,
            nav_inr=snap.get("nav_inr", rules.capital_inr),
            rules=rules,
            llm_stop=pm_out.get("stop_loss_price"),
            llm_target=pm_out.get("target_price"),
        )
        score_total = float(sc_out.get("weighted_total", 0.0))
        score_label = str(sc_out.get("label", "Avoid for now"))

        res.research_records.append({
            "date": trade_date,
            "symbol": ticker,
            "thesis": sc_out.get("thesis", []),
            "risks": sc_out.get("risks", []),
            "scores": sc_out,
            "levels": levels.as_dict(),
            "sources": cand.source_links,
            "raw_agents": {
                "news": state.get("news_output"),
                "technical": state.get("technical_output"),
                "fundamentals": state.get("fundamentals_output"),
                "bull_bear": state.get("bull_bear_output"),
                "pm": pm_out,
            },
        })

        cb_status = ledger.check_circuit_breakers(
            ticker=ticker,
            is_restricted=bool(state.get("is_restricted", False)),
            daily_llm_cost_usd=daily_llm_cost_usd,
        )
        rest_status = restriction_status_fn(ticker)
        if cand.series.upper() == "BE":
            rest_status = "RESTRICTED"
        ev_check = event_check_fn(ticker)
        recently_stopped = ticker in stopped_out_dates

        gate_res = evaluate_autopilot_gate(
            symbol=ticker,
            sector=cand.sector,
            run_date=trade_date,
            rules=rules,
            levels=levels,
            scorecard_total=score_total,
            pm_samples=state.get("pm_samples", []),
            news_output=state.get("news_output") or {},
            technical_output=state.get("technical_output") or {},
            fundamentals_output=state.get("fundamentals_output") or {},
            bull_bear_output=state.get("bull_bear_output") or {},
            nav_inr=snap.get("nav_inr", rules.capital_inr),
            cash_inr=snap.get("cash_inr", 0.0),
            open_positions_count=snap.get("open_positions", 0),
            circuit_breaker_buy_blocked=cb_status.blocks_new_buy,
            circuit_breaker_reason=", ".join(cb_status.active_names()),
            is_restricted=(rest_status == "RESTRICTED"),
            restriction_status=rest_status,
            avg_traded_value_cr=float(mdata.get("avg_traded_value_cr", cand.avg_traded_value_cr)),
            event_check=ev_check,
            data_is_fresh=True,
            is_circuit_locked=False,
            recently_stopped_out=recently_stopped,
            weekly_return_pct=weekly_return_pct,
            daily_llm_cost_usd=daily_llm_cost_usd,
        )
        db.put_gate_result(gate_res.as_dict())

        wl_item = {
            "date": trade_date,
            "symbol": ticker,
            "name": cand.name,
            "sector": cand.sector,
            "trigger": cand.trigger,
            "watch_out": cand.watch_out,
            "already_ran": cand.already_ran,
            "score": score_total,
            "label": score_label,
            "status": "QUEUED" if gate_res.passed else "SKIPPED",
            "skip_reasons": gate_res.failing_rules,
            "sources": cand.source_links,
        }
        wl_by_sym[ticker] = wl_item

        if gate_res.passed:
            gate_passing.append({
                "symbol": ticker,
                "sector": cand.sector,
                "score": score_total,
                "net_rr": levels.net_rr,
                "levels": levels,
                "pm_out": pm_out,
            })

    open_now = sum(1 for p in ledger.positions.values() if p.qty > 0)
    free_slots = max(0, rules.max_open_positions - open_now)
    selected, overflow = rank_and_select_candidates(
        gate_passing, free_slots=free_slots, remaining_daily_entries=2
    )

    for item in selected:
        lv = item["levels"]
        pm_out = item["pm_out"]
        order_row = {
            "created_date": trade_date,
            "symbol": item["symbol"],
            "qty": lv.qty,
            "entry_low": lv.entry_low,
            "entry_high": lv.entry_high,
            "stop": lv.stop_loss,
            "target1": lv.target1,
            "target2": lv.target2,
            "horizon_days": min(int(pm_out.get("horizon_days", 5)), rules.max_horizon_days),
            "sector": item["sector"],
            "kill_conditions": pm_out.get("kill_conditions", []),
            "thesis_summary": pm_out.get("primary_thesis", ""),
            "score": item["score"],
            "status": "QUEUED",
        }
        db.put_pending_order(order_row)
        res.selected_orders.append(order_row)

    for item in overflow:
        sym = item["symbol"]
        if sym in wl_by_sym:
            wl_by_sym[sym]["status"] = "SKIPPED"
            wl_by_sym[sym]["skip_reasons"] = ["no slot"]

    res.watchlist_records = list(wl_by_sym.values())
    return res
