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

from trader.alerts.slack import AlertEvent
from trader.autopilot.gate import (
    GateResult,
    compute_gate_funnel_counts,
    evaluate_autopilot_gate,
    format_candidate_gate_log,
    format_funnel_summary,
    rank_and_select_candidates,
)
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
    gate_evaluations: list[dict[str, Any]] = field(default_factory=list)
    gate_results: list[GateResult] = field(default_factory=list)
    funnel: dict[str, Any] = field(default_factory=dict)
    unknown_alert_event: AlertEvent | None = None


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
    restriction_meta_fn: Callable[[str], dict[str, Any]] | None = None,
    scanned_count: int = 0,
) -> DecideStepResult:
    """
    Compute deterministic levels & sizing, evaluate G1..G14, persist gate_results
    for every candidate, and queue top-ranked survivors into pending_orders.
    """
    res = DecideStepResult()
    gate_passing: list[dict[str, Any]] = []
    wl_by_sym: dict[str, dict[str, Any]] = {}

    # Compute real daily entries & sectors already used today (W9 / G12)
    pre_entries_today = 0
    pre_sectors_today: set[str] = set()
    seen_entry_syms: set[str] = set()
    if hasattr(db, "get_pending_orders"):
        try:
            existing_q = db.get_pending_orders(status="QUEUED")
            if isinstance(existing_q, list):
                for o in existing_q:
                    if str(o.get("created_date", ""))[:10] == trade_date:
                        sym_o = str(o.get("symbol", "")).upper()
                        if sym_o and sym_o not in seen_entry_syms:
                            seen_entry_syms.add(sym_o)
                            pre_entries_today += 1
                        sec_o = str(o.get("sector", "")).strip()
                        if sec_o:
                            pre_sectors_today.add(sec_o)
        except Exception as exc:
            logger.debug("[step5] Existing queued orders lookup skipped: %s", exc)
    if hasattr(db, "get_trades_for_date"):
        try:
            todays_trades = db.get_trades_for_date(trade_date)
            if isinstance(todays_trades, list):
                for t in todays_trades:
                    if str(t.get("side", "")).upper() == "BUY":
                        sym_t = str(t.get("ticker", "")).upper()
                        if sym_t and sym_t not in seen_entry_syms:
                            seen_entry_syms.add(sym_t)
                            pre_entries_today += 1
        except Exception as exc:
            logger.debug("[step5] Today's trades lookup skipped: %s", exc)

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

        pm_samples_list = list(state.get("pm_samples", []) or [])
        pm_sample_details_list = list(state.get("pm_sample_details", []) or [])
        state_errors = list(state.get("errors", []) or [])
        fallback_count = sum(
            1
            for err in state_errors
            if any(tok in str(err).lower() for tok in ("schema invalid", "fallback"))
        )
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
                "pm_samples": pm_samples_list,
                "pm_sample_details": pm_sample_details_list,
                "scorecard_total": score_total,
                "errors": state_errors,
                "skip_reason": state.get("skip_reason"),
                "tokens_used": state.get("tokens_used") or {},
                "llm_fallback_count": fallback_count,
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
        rmeta = dict(restriction_meta_fn(ticker)) if restriction_meta_fn else {"series": cand.series}
        if cand.series.upper() == "BE":
            rmeta["series"] = "BE"
            rmeta["source"] = rmeta.get("source") or "bhavcopy_series"
        avg_tv_cr = float(mdata.get("avg_traded_value_cr", cand.avg_traded_value_cr))
        if not mdata.get("bars") and avg_tv_cr <= 0:
            rmeta["liquidity_missing"] = True
        cb_meta = {
            "drawdown_triggered": cb_status.drawdown_triggered,
            "concentration_triggered": cb_status.concentration_triggered,
            "sector_cap_triggered": cb_status.sector_cap_triggered,
            "llm_cost_triggered": cb_status.llm_cost_triggered,
            "restricted_triggered": cb_status.restricted_triggered,
        }
        ev_check = event_check_fn(ticker)
        recently_stopped = ticker in stopped_out_dates

        latest_bar_date = str(
            mdata.get("latest_bar_date")
            or (bars[-1].get("date", "") if bars else "")
        )[:10]
        data_is_fresh = bool(bars) and latest_bar_date == trade_date
        is_circuit_locked = False
        if bars:
            last_bar = bars[-1]
            try:
                b_high = float(last_bar.get("high", 0.0))
                b_low = float(last_bar.get("low", 0.0))
                b_close = float(last_bar.get("close", 0.0))
                if b_high > 0 and b_high == b_low and b_close > 0:
                    is_circuit_locked = True
            except (TypeError, ValueError):
                pass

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
            avg_traded_value_cr=avg_tv_cr,
            event_check=ev_check,
            data_is_fresh=data_is_fresh,
            is_circuit_locked=is_circuit_locked,
            new_entries_today=pre_entries_today,
            sectors_entered_today=pre_sectors_today,
            recently_stopped_out=recently_stopped,
            weekly_return_pct=weekly_return_pct,
            daily_llm_cost_usd=daily_llm_cost_usd,
            scorecard_output=sc_out,
            pm_sample_details=state.get("pm_sample_details"),
            restriction_meta=rmeta,
            circuit_breaker_meta=cb_meta,
            latest_bar_date=latest_bar_date,
        )
        db.put_gate_result(gate_res.as_dict())
        res.gate_results.append(gate_res)
        res.gate_evaluations.extend(
            ev.as_dict(symbol=ticker, date=trade_date) for ev in gate_res.evaluations
        )
        logger.info(format_candidate_gate_log(gate_res))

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
    remaining_entries = max(0, 2 - pre_entries_today)
    selected, overflow = rank_and_select_candidates(
        gate_passing,
        free_slots=free_slots,
        remaining_daily_entries=remaining_entries,
        blocked_sectors=pre_sectors_today,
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

    if res.gate_evaluations and hasattr(db, "put_gate_evaluations"):
        try:
            db.put_gate_evaluations(res.gate_evaluations)
        except Exception as exc:
            logger.warning("[step5] Failed to persist gate_evaluations (non-fatal): %s", exc)

    researched_count = sum(
        1 for c in candidates if (ticker_states.get(c.symbol, {}).get("pm_output") is not None)
    )
    buy_proposals_count = sum(
        1
        for c in candidates
        if ((ticker_states.get(c.symbol, {}).get("pm_output") or {}).get("decision") == "BUY")
    )
    pm_hold_count = sum(
        1
        for c in candidates
        if ((ticker_states.get(c.symbol, {}).get("pm_output") or {}).get("decision") == "HOLD")
    )
    pm_other_count = sum(
        1
        for c in candidates
        if (
            (ticker_states.get(c.symbol, {}).get("pm_output") or {}).get("decision")
            not in (None, "", "BUY", "HOLD")
        )
    )
    skipped_budget_count = sum(
        1 for c in candidates if ticker_states.get(c.symbol, {}).get("skip_reason") == "BUDGET"
    )
    research_failed_count = sum(
        1
        for c in candidates
        if ticker_states.get(c.symbol, {}).get("skip_reason") != "BUDGET"
        and ticker_states.get(c.symbol, {}).get("pm_output") is None
        and bool(ticker_states.get(c.symbol, {}).get("errors"))
    )
    llm_fallback_count = sum(
        1
        for c in candidates
        for err in (ticker_states.get(c.symbol, {}).get("errors") or [])
        if any(tok in str(err).lower() for tok in ("schema invalid", "fallback"))
    )
    trigger_breakdown: dict[str, int] = {}
    for c in candidates:
        tl = (c.trigger or "").lower()
        if "breakout" in tl:
            trigger_breakdown["breakout"] = trigger_breakdown.get("breakout", 0) + 1
        elif "volume surge" in tl:
            trigger_breakdown["volume_surge"] = trigger_breakdown.get("volume_surge", 0) + 1
        elif "news catalyst" in tl:
            trigger_breakdown["news_catalyst"] = trigger_breakdown.get("news_catalyst", 0) + 1
        elif "fallback" in tl:
            trigger_breakdown["fallback_seed"] = trigger_breakdown.get("fallback_seed", 0) + 1
        else:
            trigger_breakdown["other"] = trigger_breakdown.get("other", 0) + 1
    asm_unknown_count = sum(
        1
        for gr in res.gate_results
        for ev in gr.evaluations
        if ev.gate_id == "G3" and ev.status == "UNKNOWN"
    )
    event_unknown_count = sum(
        1
        for gr in res.gate_results
        for ev in gr.evaluations
        if ev.gate_id == "G10" and ev.status == "UNKNOWN"
    )

    funnel = compute_gate_funnel_counts(
        scanned_count=scanned_count or len(candidates),
        candidates_count=len(candidates),
        researched_count=researched_count,
        buy_proposals_count=buy_proposals_count,
        passed_all_gates_count=len(gate_passing),
        queued_count=len(res.selected_orders),
        gate_results=res.gate_results,
    )
    funnel.update({
        "pm_buy": buy_proposals_count,
        "pm_hold": pm_hold_count,
        "pm_other": pm_other_count,
        "research_failed": research_failed_count,
        "skipped_budget": skipped_budget_count,
        "llm_fallback_count": llm_fallback_count,
        "scan_trigger_breakdown": trigger_breakdown,
        "asm_unknown_count": asm_unknown_count,
        "event_unknown_count": event_unknown_count,
    })
    res.funnel = funnel
    logger.info(format_funnel_summary(funnel))

    gated_cnt = funnel.get("gated_candidates", 0)
    unknown_cnt = funnel.get("candidates_with_unknown", 0)
    if gated_cnt > 0 and (unknown_cnt / gated_cnt) > 0.30:
        res.unknown_alert_event = AlertEvent(
            kind="GATE_DATA_UNKNOWN",
            severity="URGENT",
            run_date=trade_date,
            payload={
                "candidates_with_unknown": unknown_cnt,
                "total_candidates": gated_cnt,
                "pct_unknown": round(100.0 * unknown_cnt / gated_cnt, 1),
                "unknown_gates": funnel.get("unknown_gates", []),
            },
        )

    return res
