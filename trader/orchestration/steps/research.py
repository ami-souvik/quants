"""
Purpose: Step 4 — discover candidates across the universe and run the LangGraph research + scorecard pipeline.
Reads: bhavcopy_bars (NIFTY 500 equity 21-day window) or fallback bars, RSS news, corporate actions, FII/DII flows, LLM budget.
Writes: decisions (via graph persist_postgres node).
Emits: none.
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md, docs/09-modules.md
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from trader.config.rules import EffectiveRules
from trader.discovery.scanner import Candidate, scan_candidates
from trader.discovery.universe import get_liquid_universe
from trader.ledger.paper_trade import PaperTradingLedger
from trader.orchestration.state import empty_ticker_state

logger = logging.getLogger(__name__)


@dataclass
class ResearchStepResult:
    candidates: list[Candidate] = field(default_factory=list)
    ticker_states: dict[str, dict[str, Any]] = field(default_factory=dict)
    total_cost_usd: float = 0.0
    budget_exhausted_symbols: list[str] = field(default_factory=list)
    current_prices: dict[str, float] = field(default_factory=dict)
    scanned_count: int = 0


def run_research_step(
    *,
    trade_date: str,
    rules: EffectiveRules,
    ledger: PaperTradingLedger,
    compiled_graph: Any,
    daily_cost_ref: list[float],
    macro_ctx: dict[str, Any],
    fii_dii: dict[str, Any],
    lessons_context: str,
    max_candidates: int,
    fetch_bars_fn: Callable[[str], list[dict[str, Any]]],
    build_market_data_fn: Callable[[str], dict[str, Any]],
    fetch_news_fn: Callable[[str, str], list[dict[str, Any]]],
    fetch_corp_actions_fn: Callable[[str], list[dict[str, Any]]],
    restriction_status_fn: Callable[[str], str],
    fetch_scan_bars_fn: Callable[[], dict[str, list[dict[str, Any]]]] | None = None,
    override_candidates: list[Candidate] | None = None,
    override_scanned_count: int | None = None,
) -> ResearchStepResult:
    """
    Scan all liquid NSE universe candidates (or use `override_candidates` from the
    deterministic full-EQ screen, including an empty list for zero LLM cost) and run
    the LangGraph research pipeline for each candidate.
    Stops researching new candidates if daily LLM budget is exhausted (G14).
    """
    res = ResearchStepResult()

    if override_candidates is not None:
        candidates = list(override_candidates)
        res.candidates = candidates
        res.scanned_count = int(override_scanned_count) if override_scanned_count is not None else len(candidates)
    else:
        if fetch_scan_bars_fn is not None:
            universe_bars = fetch_scan_bars_fn()
            for sym, bars in universe_bars.items():
                if bars:
                    res.current_prices[sym] = float(bars[-1]["close"])
        else:
            universe_bars = {}
            for meta in get_liquid_universe():
                try:
                    bars = fetch_bars_fn(meta.symbol)
                    if bars:
                        universe_bars[meta.symbol] = bars
                        res.current_prices[meta.symbol] = float(bars[-1]["close"])
                except Exception:
                    continue

        res.scanned_count = len(universe_bars)
        fii_net = float(fii_dii.get("fii_net_buy_cr", 0.0)) + float(fii_dii.get("dii_net_buy_cr", 0.0))
        candidates = scan_candidates(
            market_bars=universe_bars,
            fii_dii_net_cr=fii_net,
            max_candidates=max_candidates,
        )
        res.candidates = candidates

    for cand in candidates:
        ticker = cand.symbol
        if daily_cost_ref[0] >= rules.daily_llm_budget_usd:
            logger.warning("[step4] Daily LLM budget exhausted ($%.4f) — skipping %s", daily_cost_ref[0], ticker)
            res.budget_exhausted_symbols.append(ticker)
            st = empty_ticker_state(ticker=ticker, company_name=cand.name, sector=cand.sector)
            st["skip_reason"] = "BUDGET"
            res.ticker_states[ticker] = st
            continue

        t0 = time.time()
        state = empty_ticker_state(ticker=ticker, company_name=cand.name, sector=cand.sector)
        try:
            mdata = build_market_data_fn(ticker)
            mdata["macro_context"] = macro_ctx
            res.current_prices[ticker] = mdata["close_price"]

            news = fetch_news_fn(ticker, cand.name)
            try:
                corp = fetch_corp_actions_fn(ticker)
            except Exception:
                corp = []

            snap = ledger.portfolio_snapshot({ticker: mdata["close_price"]})
            cur_pos = ledger.current_position_for(ticker)
            rest_status = restriction_status_fn(ticker)

            state.update({
                "market_data": mdata,
                "news_articles": news,
                "corporate_actions": corp,
                "fii_dii": fii_dii,
                "portfolio_snapshot": snap,
                "current_position": cur_pos,
                "lessons_context": lessons_context,
                "is_restricted": (rest_status == "RESTRICTED"),
            })
            state = compiled_graph.invoke(state)
        except Exception as exc:
            logger.exception("[step4] Pipeline failed for %s: %s", ticker, exc)
            state["errors"] = list(state.get("errors", [])) + [f"Pipeline error: {exc}"]

        state["processing_time_ms"] = int((time.time() - t0) * 1000)
        res.ticker_states[ticker] = state
        res.total_cost_usd += sum(v.get("cost_usd", 0.0) for v in state.get("tokens_used", {}).values())

    return res
