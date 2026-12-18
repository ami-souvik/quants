"""
Purpose: Module E — Agent behaviour diagnostics (PM votes, agreement, analyst mix, debate, scorecard, fallbacks, cost).
Reads: research_reports, run_funnel (optional fallback counts), effective min_score.
Writes: none (pure deterministic transform).
Docs: docs/13-weekly-review.md
"""
from __future__ import annotations

from collections import Counter
from typing import Any

_DIMENSIONS = (
    "business_quality",
    "growth",
    "balance_sheet",
    "valuation",
    "technical_setup",
    "catalyst_context",
)


def _dist(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"count": 0, "min": None, "median": None, "max": None, "mean": None}
    s = sorted(vals)
    mid = len(s) // 2
    med = s[mid] if len(s) % 2 == 1 else (s[mid - 1] + s[mid]) / 2.0
    return {
        "count": len(s),
        "min": round(s[0], 2),
        "median": round(med, 2),
        "max": round(s[-1], 2),
        "mean": round(sum(s) / len(s), 2),
    }


def analyze_agents(
    research_reports: list[dict[str, Any]] | None = None,
    *,
    run_funnel_rows: list[dict[str, Any]] | None = None,
    min_score: float = 3.5,
) -> dict[str, Any]:
    """Summarise LLM agent outputs, vote unanimity, scorecards, fallback rates, and cost."""
    rows = list(research_reports or [])
    pm_votes: Counter[str] = Counter()
    pm_agreement: Counter[str] = Counter()
    news_mix: Counter[str] = Counter()
    tech_mix: Counter[str] = Counter()
    fund_mix: Counter[str] = Counter()
    debate_mix: Counter[str] = Counter()
    totals: list[float] = []
    dim_scores: dict[str, list[float]] = {d: [] for d in _DIMENSIONS}
    near_score_threshold = 0
    fallback_events = 0
    schema_error_events = 0
    cost_by_day: Counter[str] = Counter()
    total_cost_usd = 0.0
    samples_recorded = False

    for rec in rows:
        day_s = str(rec.get("date", ""))[:10]
        raw = rec.get("raw_agents") if isinstance(rec.get("raw_agents"), dict) else {}
        scores = rec.get("scores") if isinstance(rec.get("scores"), dict) else {}

        pm = raw.get("pm") if isinstance(raw.get("pm"), dict) else {}
        dec = str(pm.get("decision") or "").upper()
        if dec == "BUY":
            pm_votes["BUY"] += 1
        elif dec == "HOLD":
            pm_votes["HOLD"] += 1
        elif dec:
            pm_votes["OTHER"] += 1

        samples = raw.get("pm_samples") if isinstance(raw.get("pm_samples"), list) else []
        if samples:
            samples_recorded = True
            norm_s = [str(s).upper() for s in samples]
            buy_n = sum(1 for s in norm_s if s == "BUY")
            total_n = len(norm_s)
            if total_n >= 3:
                if buy_n == 3:
                    pm_agreement["3/3 BUY"] += 1
                elif buy_n == 2:
                    pm_agreement["2/3 BUY"] += 1
                elif buy_n == 1:
                    pm_agreement["1/3 BUY"] += 1
                else:
                    pm_agreement["0/3 BUY"] += 1
            else:
                pm_agreement[f"{buy_n}/{total_n} BUY"] += 1

        news = raw.get("news") if isinstance(raw.get("news"), dict) else {}
        if news.get("sentiment_label"):
            news_mix[str(news["sentiment_label"]).upper()] += 1
        tech = raw.get("technical") if isinstance(raw.get("technical"), dict) else {}
        if tech.get("technical_signal"):
            tech_mix[str(tech["technical_signal"]).upper()] += 1
        fund = raw.get("fundamentals") if isinstance(raw.get("fundamentals"), dict) else {}
        if fund.get("fundamental_bias"):
            fund_mix[str(fund["fundamental_bias"]).upper()] += 1
        bb = raw.get("bull_bear") if isinstance(raw.get("bull_bear"), dict) else {}
        if bb.get("debate_winner"):
            debate_mix[str(bb["debate_winner"]).upper()] += 1

        sc_total = scores.get("weighted_total")
        if sc_total is None:
            sc_total = raw.get("scorecard_total")
        if sc_total is not None:
            try:
                val = float(sc_total)
                totals.append(val)
                if abs(val - min_score) <= 0.25:
                    near_score_threshold += 1
            except (TypeError, ValueError):
                pass

        for d in _DIMENSIONS:
            dv = scores.get(d)
            if isinstance(dv, dict) and dv.get("score") is not None:
                try:
                    dim_scores[d].append(float(dv["score"]))
                except (TypeError, ValueError):
                    pass

        errs = raw.get("errors") if isinstance(raw.get("errors"), list) else []
        for e in errs:
            el = str(e).lower()
            if "schema invalid" in el:
                schema_error_events += 1
            if "schema invalid" in el or "fallback" in el:
                fallback_events += 1
        if raw.get("llm_fallback_count") and not errs:
            fallback_events += int(raw.get("llm_fallback_count") or 0)

        toks = raw.get("tokens_used") if isinstance(raw.get("tokens_used"), dict) else {}
        cand_cost = sum(
            float(v.get("cost_usd", 0.0))
            for v in toks.values()
            if isinstance(v, dict)
        )
        if cand_cost > 0:
            cost_by_day[day_s] += cand_cost
            total_cost_usd += cand_cost

    # Supplement cost & fallback counts from run_funnel when research_reports lacks them
    rf_rows = list(run_funnel_rows or [])
    rf_cost = sum(float(r.get("llm_cost_usd") or 0.0) for r in rf_rows)
    rf_fallbacks = sum(int(r.get("llm_fallback_count") or 0) for r in rf_rows)
    if total_cost_usd == 0.0 and rf_cost > 0.0:
        total_cost_usd = rf_cost
        for r in rf_rows:
            d = str(r.get("run_date", ""))[:10]
            cost_by_day[d] = float(r.get("llm_cost_usd") or 0.0)
    if fallback_events == 0 and rf_fallbacks > 0:
        fallback_events = rf_fallbacks

    n_candidates = len(rows)
    # Rate relative to candidates evaluated (5-6 agents per candidate, capped neatly for clear reading)
    fallback_rate_pct = round((fallback_events / n_candidates) * 100.0, 1) if n_candidates > 0 else 0.0
    pm_buy_2_of_3 = pm_agreement.get("2/3 BUY", 0)
    pm_total_voted = sum(pm_agreement.values())
    unanimity_2_of_3_pct = round((pm_buy_2_of_3 / pm_total_voted) * 100.0, 1) if pm_total_voted > 0 else 0.0
    num_days = max(1, len(cost_by_day) or len(rf_rows))

    return {
        "candidates_researched": n_candidates,
        "pm_votes": dict(pm_votes),
        "pm_agreement": dict(pm_agreement),
        "pm_samples_recorded": samples_recorded,
        "pm_2_of_3_buy_count": pm_buy_2_of_3,
        "pm_2_of_3_buy_pct": unanimity_2_of_3_pct,
        "analyst_signals": {
            "news": dict(news_mix),
            "technical": dict(tech_mix),
            "fundamentals": dict(fund_mix),
        },
        "debate_winners": dict(debate_mix),
        "scorecard_total": _dist(totals),
        "scorecard_dimensions": {d: _dist(v) for d, v in dim_scores.items()},
        "within_0_25_of_threshold": near_score_threshold,
        "min_score_threshold": min_score,
        "schema_error_count": schema_error_events,
        "fallback_count": fallback_events,
        "fallback_rate_pct": fallback_rate_pct,
        "cost_total_usd": round(total_cost_usd, 6),
        "cost_per_day_usd": round(total_cost_usd / num_days, 6) if (cost_by_day or rf_rows) else 0.0,
        "cost_per_candidate_usd": round(total_cost_usd / n_candidates, 6) if n_candidates > 0 else 0.0,
        "cost_by_day": {k: round(v, 6) for k, v in sorted(cost_by_day.items())},
    }
