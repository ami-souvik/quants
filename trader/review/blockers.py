"""
Purpose: Module B — Gate blocker analysis (counts, sole blockers, common pairs, data vs strategy split, WoW trend).
Reads: gate_results, gate_evaluations, and optional previous week blockers dict.
Writes: none (pure deterministic transform).
Docs: docs/13-weekly-review.md, docs/04-autopilot-gate.md
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any

_RULE_NAMES = {
    "G1": "Autopilot & paper mode",
    "G2": "Circuit breakers",
    "G3": "Clean & liquid",
    "G4": "Size & cost cap",
    "G5": "Slots & cash",
    "G6": "Net R:R >= min",
    "G7": "Horizon stop distance",
    "G8": "Scorecard threshold",
    "G9": "Agent agreement",
    "G10": "Event window",
    "G11": "Fresh data & no circuit lock",
    "G12": "Daily & sector limits",
    "G13": "Weekly loss brake",
    "G14": "LLM daily budget",
}


def _classify_from_detail(rule_id: str, detail: str, status: str | None = None) -> str:
    if status == "UNKNOWN":
        return "data"
    low = (detail or "").lower()
    if any(tok in low for tok in ("unknown", "unreachable", "unreadable", "stale", "unavailable", "not checked")):
        return "data"
    return "strategy"


def analyze_blockers(
    gate_results: list[dict[str, Any]] | None = None,
    *,
    gate_evaluations: list[dict[str, Any]] | None = None,
    prev_blockers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Summarise gate failures across the week, distinguishing data-caused blocks
    from strategy-caused blocks, sole blockers, and common failure pairs.
    """
    gr_rows = list(gate_results or [])
    ev_rows = list(gate_evaluations or [])

    # Index gate_evaluations by (date, symbol, gate_id) for accurate cause/status lookup
    ev_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for ev in ev_rows:
        key = (str(ev.get("date", ""))[:10], str(ev.get("symbol", "")).upper(), str(ev.get("gate_id", "")))
        ev_map[key] = ev

    total_evals = len(gr_rows)
    passed_evals = 0
    rule_totals: Counter[str] = Counter()
    rule_data: Counter[str] = Counter()
    rule_strategy: Counter[str] = Counter()
    sole_blockers: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    evals_with_data_block = 0

    for g in gr_rows:
        date_s = str(g.get("date", ""))[:10]
        sym = str(g.get("symbol", "")).upper()
        failing = list(g.get("failing_rules") or [])
        rule_causes = g.get("rule_causes") if isinstance(g.get("rule_causes"), dict) else {}
        structured = g.get("structured_rules") if isinstance(g.get("structured_rules"), list) else []
        rules_raw = g.get("rules") if isinstance(g.get("rules"), list) else []
        detail_map = {str(r.get("id", "")): str(r.get("detail", "")) for r in rules_raw if isinstance(r, dict)}
        struct_map = {str(r.get("id", "")): r for r in structured if isinstance(r, dict)}

        if not failing:
            passed_evals += 1
            continue

        if len(failing) == 1:
            sole_blockers[failing[0]] += 1
        elif len(failing) >= 2:
            for a, b in combinations(sorted(set(failing)), 2):
                pair_counts[(a, b)] += 1

        has_data_cause = False
        for rid in failing:
            rule_totals[rid] += 1
            ev = ev_map.get((date_s, sym, rid))
            sr = struct_map.get(rid)
            if sr and sr.get("cause") in ("data", "strategy"):
                cause = str(sr["cause"])
            elif rid in rule_causes and rule_causes[rid] in ("data", "strategy"):
                cause = str(rule_causes[rid])
            elif ev is not None:
                cause = str(ev.get("cause") or _classify_from_detail(rid, str(ev.get("reason", "")), str(ev.get("status", ""))))
            else:
                cause = _classify_from_detail(rid, detail_map.get(rid, ""))

            if cause == "data":
                rule_data[rid] += 1
                has_data_cause = True
            else:
                rule_strategy[rid] += 1

        if has_data_cause:
            evals_with_data_block += 1

    prev_by_rule: dict[str, int] = {}
    if prev_blockers and isinstance(prev_blockers.get("rules"), list):
        for r in prev_blockers["rules"]:
            if isinstance(r, dict) and r.get("rule_id"):
                prev_by_rule[str(r["rule_id"])] = int(r.get("fail_count") or 0)

    def _rule_sort_key(rid: str) -> tuple[int, int, str]:
        return (-rule_totals[rid], -sole_blockers[rid], rid)

    rules_list: list[dict[str, Any]] = []
    for rid in sorted(rule_totals.keys(), key=_rule_sort_key):
        fails = int(rule_totals[rid])
        data_c = int(rule_data[rid])
        strat_c = int(rule_strategy[rid])
        share = round((fails / total_evals) * 100.0, 1) if total_evals > 0 else 0.0
        data_share = round((data_c / fails) * 100.0, 1) if fails > 0 else 0.0
        prev_cnt = prev_by_rule.get(rid)
        delta_wow = (fails - prev_cnt) if prev_cnt is not None else None
        rules_list.append({
            "rule_id": rid,
            "name": _RULE_NAMES.get(rid, rid),
            "fail_count": fails,
            "share_pct": share,
            "sole_blocker_count": int(sole_blockers[rid]),
            "data_count": data_c,
            "strategy_count": strat_c,
            "data_share_pct": data_share,
            "primary_cause": "data" if data_c > strat_c else "strategy",
            "prev_fail_count": prev_cnt,
            "delta_wow": delta_wow,
        })

    top_pairs = [
        {"pair": [a, b], "label": f"{a} + {b}", "count": cnt}
        for (a, b), cnt in pair_counts.most_common(5)
    ]

    data_blocked_pct = round((evals_with_data_block / total_evals) * 100.0, 1) if total_evals > 0 else 0.0
    total_data_blocks = sum(rule_data.values())
    total_strategy_blocks = sum(rule_strategy.values())

    return {
        "total_evaluations": total_evals,
        "passed_evaluations": passed_evals,
        "blocked_evaluations": total_evals - passed_evals,
        "evaluations_with_data_block": evals_with_data_block,
        "data_blocked_pct": data_blocked_pct,
        "total_data_blocks": total_data_blocks,
        "total_strategy_blocks": total_strategy_blocks,
        "top_blocker": rules_list[0] if rules_list else None,
        "rules": rules_list,
        "sole_blockers": [
            {"rule_id": rid, "count": cnt}
            for rid, cnt in sole_blockers.most_common()
        ],
        "common_pairs": top_pairs,
        "has_previous_week": prev_blockers is not None,
    }
