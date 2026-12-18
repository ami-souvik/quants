"""
Purpose: Findings engine — turns deterministic analysis dicts into ranked findings and engineering actions.
Reads: funnel, blockers, sensitivity, near_misses, agents, data_health, regime, performance, eval_clock, config_diff.
Writes: none (pure deterministic transform). Data findings become engineering_actions, never rule proposals.
Docs: docs/13-weekly-review.md, docs/12-evaluation.md
"""
from __future__ import annotations

from typing import Any

_SEVERITY_RANK = {"URGENT": 0, "WARN": 1, "INFO": 2}


def _diagnose_zero_activity_chain(
    funnel: dict[str, Any],
    blockers: dict[str, Any],
    pending_orders: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str], str]:
    """
    Determine the exact primary cause of zero fills & zero closed trades in priority order:
      1. no candidates (scanner or market)
      2. research failures
      3. no BUY proposals (agents)
      4. all blocked at gate (top rules + data vs strategy)
      5. queued but all expired (gap rule)
      6. queued and unfilled (no data)
    Returns (primary_cause_key, contributing_causes, evidence_text).
    """
    totals = funnel.get("totals") or {}
    cands = int(totals.get("candidates") or 0)
    researched = int(totals.get("researched") or 0)
    res_failed = int(totals.get("research_failed") or 0)
    pm_buy = int(totals.get("pm_buy") or 0)
    gate_eval = int(totals.get("gate_evaluated") or 0)
    gate_pass = int(totals.get("gate_passed") or 0)
    queued = int(totals.get("queued") or 0)
    expired = int(totals.get("expired") or 0)

    contributing: list[str] = []
    po_rows = list(pending_orders or [])
    if not expired and po_rows:
        expired = sum(1 for p in po_rows if str(p.get("status", "")).upper() == "EXPIRED")

    if cands == 0:
        return (
            "no_candidates",
            [],
            "0 candidates surfaced by the scanner across the week.",
        )

    if res_failed > 0 and researched == 0:
        return (
            "research_failures",
            [],
            f"{cands} candidates scanned, 0 researched ({res_failed} research failures).",
        )
    if res_failed > 0:
        contributing.append(f"{res_failed} research failures")

    if pm_buy == 0 and researched > 0:
        return (
            "no_buy_proposals",
            contributing,
            f"{researched} candidates researched, 0 PM BUY proposals (HOLD/other dominated).",
        )

    if gate_eval > 0 and gate_pass == 0:
        top_rules = (blockers.get("rules") or [])[:3]
        if top_rules:
            rule_summary = ", ".join(
                f"{r['rule_id']} ({r['fail_count']}/{gate_eval}, {r['primary_cause']}-caused)"
                for r in top_rules
            )
            evidence = f"{gate_eval} candidates evaluated at gate, 0 passed. Top blockers: {rule_summary}."
        else:
            evidence = f"{gate_eval} candidates evaluated at gate, 0 passed."
        return ("all_blocked_at_gate", contributing, evidence)

    if queued > 0 and expired >= queued:
        return (
            "queued_all_expired",
            contributing,
            f"{queued} orders queued, {expired} expired (open-gap or no-data rule).",
        )

    if queued > 0:
        return (
            "queued_unfilled",
            contributing,
            f"{queued} orders queued but 0 filled yet (awaiting next session open or bar data).",
        )

    return (
        "all_blocked_at_gate",
        contributing,
        f"0 fills and 0 closed trades (candidates={cands}, researched={researched}, buy={pm_buy}, gate_passed={gate_pass}).",
    )


def generate_findings(
    *,
    funnel: dict[str, Any],
    blockers: dict[str, Any],
    sensitivity: dict[str, Any],
    near_misses: dict[str, Any],
    agents: dict[str, Any],
    data_health: dict[str, Any],
    regime: dict[str, Any],
    performance: dict[str, Any],
    eval_clock: dict[str, Any],
    config_diff: dict[str, Any],
    pending_orders: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Evaluate all diagnostic finding triggers and return:
      - findings: ranked list sorted by severity (URGENT, WARN, INFO)
      - engineering_actions: separate data/infra action items (never rule proposals)
    """
    findings: list[dict[str, Any]] = []
    eng_actions: list[dict[str, Any]] = []

    totals = funnel.get("totals") or {}
    fills_week = int(totals.get("filled") or 0)
    closed_week = int(totals.get("closed") or 0)
    total_evals = int(blockers.get("total_evaluations") or 0)

    # 1. ZERO_ACTIVITY
    if fills_week == 0 and closed_week == 0:
        primary_cause, contributing, ev_text = _diagnose_zero_activity_chain(
            funnel, blockers, pending_orders=pending_orders
        )
        contrib_note = f" Contributing: {', '.join(contributing)}." if contributing else ""
        action_map = {
            "no_candidates": "Check scanner thresholds and market breadth context below; verify Bhavcopy bars loaded.",
            "research_failures": "Inspect LLM provider logs and error counts in /logs before changing any strategy rules.",
            "no_buy_proposals": "Inspect PM votes and analyst signal mix in Agent Behaviour; check fallback rate.",
            "all_blocked_at_gate": "Fix any data-caused blockers first; otherwise inspect sensitivity and near-miss cohorts.",
            "queued_all_expired": "Inspect pending_orders expiry reasons (gap above zone vs no data).",
            "queued_unfilled": "Verify next-session open bars arrived and settle step ran.",
        }
        findings.append({
            "id": "ZERO_ACTIVITY",
            "severity": "WARN",
            "title": f"Zero trades this week — primary cause: {primary_cause.replace('_', ' ')}",
            "primary_cause": primary_cause,
            "contributing_causes": contributing,
            "evidence": ev_text + contrib_note,
            "suggested_action": action_map.get(primary_cause, "Inspect funnel drop-offs and blockers."),
            "proposal": None,
        })

    # 2. DATA_BLOCKED (> 20% of gate evaluations failed with a data cause)
    data_blocked_pct = float(blockers.get("data_blocked_pct") or 0.0)
    if total_evals > 0 and data_blocked_pct > 20.0:
        data_rules = [r["rule_id"] for r in (blockers.get("rules") or []) if r.get("data_count", 0) > 0]
        item = {
            "id": "DATA_BLOCKED",
            "severity": "URGENT",
            "title": f"Data failures blocked {data_blocked_pct:.1f}% of gate evaluations",
            "evidence": (
                f"{blockers.get('evaluations_with_data_block', 0)}/{total_evals} evaluations "
                f"had data-caused blocks on: {', '.join(data_rules) or 'unknown'}."
            ),
            "suggested_action": "Fix upstream data feed / UNKNOWN lookups (engineering issue, not a rule change).",
            "proposal": None,
        }
        findings.append(item)
        eng_actions.append({
            "id": "FIX_DATA_BLOCKED",
            "severity": "URGENT",
            "area": "Data Feeds",
            "summary": item["title"],
            "detail": item["evidence"],
            "rules_affected": data_rules,
        })

    # 3. RULE_DOMINANCE (one rule fails >= 70% of evaluations)
    for r in blockers.get("rules") or []:
        if total_evals > 0 and float(r.get("share_pct") or 0.0) >= 70.0:
            rid = r["rule_id"]
            sens_r = (sensitivity.get("rules") or {}).get(rid) or {}
            dist = sens_r.get("distribution") or {}
            dist_note = (
                f" Value dist: min={dist.get('min')}, med={dist.get('median')}, max={dist.get('max')}."
                if dist.get("count")
                else ""
            )
            findings.append({
                "id": "RULE_DOMINANCE",
                "severity": "WARN",
                "title": f"{rid} ({r['name']}) dominates blocks ({r['share_pct']:.0f}%)",
                "evidence": (
                    f"{r['fail_count']}/{total_evals} evaluations failed {rid} "
                    f"(sole blocker: {r['sole_blocker_count']}, {r['data_count']} data / {r['strategy_count']} strategy)."
                    + dist_note
                ),
                "suggested_action": (
                    "Resolve data source failures first."
                    if r.get("primary_cause") == "data"
                    else f"Review {rid} threshold sensitivity and near-miss outcomes before considering any override."
                ),
                "proposal": None,
            })

    # 4. NEAR_MISS_SIGNAL (cohort n >= 30 and clearly positive expectancy)
    for cohort in near_misses.get("cohorts") or []:
        n = int(cohort.get("sample_size") or 0)
        avg_r = cohort.get("avg_r")
        hit = cohort.get("hit_rate_pct")
        if n >= 30 and avg_r is not None and avg_r >= 0.35:
            findings.append({
                "id": "NEAR_MISS_SIGNAL",
                "severity": "INFO",
                "title": f"Near-miss cohort for {cohort['rule_id']} shows positive counterfactual R",
                "evidence": (
                    f"n={n}, hit rate={hit}%, avg R={avg_r:+.2f}R "
                    f"(counterfactual, not real P&L)."
                ),
                "suggested_action": f"Inspect proposal eligibility for {cohort['rule_id']} (manual approval only).",
                "proposal": None,
            })

    # 5. AGENT_FALLBACKS (> 10%)
    fb_rate = float(agents.get("fallback_rate_pct") or 0.0)
    if agents.get("candidates_researched", 0) > 0 and fb_rate > 10.0:
        item = {
            "id": "AGENT_FALLBACKS",
            "severity": "URGENT" if fb_rate > 25.0 else "WARN",
            "title": f"Elevated LLM fallback rate ({fb_rate:.1f}%)",
            "evidence": (
                f"{agents.get('fallback_count', 0)} fallback/schema-error events across "
                f"{agents.get('candidates_researched', 0)} researched candidates — possible silent HOLDs."
            ),
            "suggested_action": "Inspect schema validation errors and model provider stability in /logs.",
            "proposal": None,
        }
        findings.append(item)
        eng_actions.append({
            "id": "FIX_AGENT_FALLBACKS",
            "severity": item["severity"],
            "area": "LLM Reliability",
            "summary": item["title"],
            "detail": item["evidence"],
            "rules_affected": ["G9", "G8"],
        })

    # 6. AGENT_UNANIMITY_STRICT (PM BUY samples frequently 2 of 3)
    pm_2_3_cnt = int(agents.get("pm_2_of_3_buy_count") or 0)
    pm_2_3_pct = float(agents.get("pm_2_of_3_buy_pct") or 0.0)
    if pm_2_3_cnt >= 2 and pm_2_3_pct >= 25.0:
        findings.append({
            "id": "AGENT_UNANIMITY_STRICT",
            "severity": "INFO",
            "title": f"PM unanimity rule (G9) blocked {pm_2_3_cnt} 2/3-BUY split votes",
            "evidence": f"{pm_2_3_cnt} candidates ({pm_2_3_pct:.1f}% of voted) scored 2/3 BUY (information only).",
            "suggested_action": "Track near-miss cohort for G9 before reconsidering unanimity.",
            "proposal": None,
        })

    # 7. LOW_SIGNAL_REGIME
    if regime.get("label") == "LOW_BREADTH_RISK_OFF":
        findings.append({
            "id": "LOW_SIGNAL_REGIME",
            "severity": "INFO",
            "title": "Low-breadth market regime explains fewer breakouts",
            "evidence": (
                f"{regime.get('pct_above_50d_sma')}% above 50D SMA, "
                f"{regime.get('pct_at_20d_high')}% at 20D high, "
                f"median vol ratio {regime.get('median_volume_ratio')}."
            ),
            "suggested_action": "Context only — do not loosen strategy rules solely for a weak tape.",
            "proposal": None,
        })

    # 8. EVAL_CLOCK_SLOW (projected > 26 weeks)
    proj_w = eval_clock.get("projected_weeks_to_50")
    if proj_w is not None and proj_w > 26.0:
        findings.append({
            "id": "EVAL_CLOCK_SLOW",
            "severity": "WARN",
            "title": f"Evaluation clock projected at {proj_w:.1f} weeks (> 26w)",
            "evidence": (
                f"{eval_clock.get('closed_trades', 0)}/{eval_clock.get('target_trades', 50)} closed trades; "
                f"pace {eval_clock.get('trades_per_week', 0)}/wk over last 4 weeks."
            ),
            "suggested_action": "Confirm whether zero/slow entries stem from data blocks or strategy strictness.",
            "proposal": None,
        })

    # 9. CONFIG_CHANGED
    if config_diff.get("changed"):
        cnt = int(config_diff.get("change_count") or len(config_diff.get("changes") or []))
        changed_keys = ", ".join(c["key"] for c in (config_diff.get("changes") or [])[:5])
        findings.append({
            "id": "CONFIG_CHANGED",
            "severity": "WARN",
            "title": f"Configuration changed ({cnt} field{'s' if cnt != 1 else ''}) since last week",
            "evidence": f"Changed: {changed_keys}. Changes during evaluation reset config comparability.",
            "suggested_action": "Keep configuration frozen across the 60-day / 50-trade evaluation window.",
            "proposal": None,
        })

    # 10. RUN_GAPS
    missed = list(data_health.get("missed_days") or [])
    if missed:
        item = {
            "id": "RUN_GAPS",
            "severity": "URGENT",
            "title": f"{len(missed)} expected trading day(s) missed",
            "evidence": f"Missing completed runs on: {', '.join(missed)}.",
            "suggested_action": "Check GitHub Actions schedules and watchdog logs; backfill missed days if needed.",
            "proposal": None,
        }
        findings.append(item)
        eng_actions.append({
            "id": "FIX_RUN_GAPS",
            "severity": "URGENT",
            "area": "Scheduler / Ops",
            "summary": item["title"],
            "detail": item["evidence"],
            "rules_affected": [],
        })

    findings.sort(key=lambda f: (_SEVERITY_RANK.get(str(f.get("severity", "INFO")), 9), str(f.get("id", ""))))
    return findings, eng_actions
