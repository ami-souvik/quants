"""
Purpose: Module C — Threshold sensitivity analysis for numeric gate rules (informational only).
Reads: gate_results / gate_evaluations with structured numeric values and effective rules.
Writes: none (pure deterministic transform). Never alters any rule or threshold.
Docs: docs/13-weekly-review.md, docs/04-autopilot-gate.md
"""
from __future__ import annotations

import re
from typing import Any

_NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 3)


def _distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "p10": None, "median": None, "p90": None, "max": None}
    s = sorted(values)
    return {
        "count": len(s),
        "min": round(s[0], 3),
        "p10": _quantile(s, 0.10),
        "median": _quantile(s, 0.50),
        "p90": _quantile(s, 0.90),
        "max": round(s[-1], 3),
    }


def _extract_rule_value(
    gate_row: dict[str, Any],
    rule_id: str,
    ev_map: dict[tuple[str, str, str], dict[str, Any]],
) -> float | None:
    # 1. structured_rules on gate_results
    for sr in gate_row.get("structured_rules") or []:
        if isinstance(sr, dict) and sr.get("id") == rule_id and sr.get("value") is not None:
            try:
                return float(sr["value"])
            except (TypeError, ValueError):
                pass
    # 2. levels on gate_results
    lv = gate_row.get("levels") or {}
    if isinstance(lv, dict):
        key_map = {"G6": "net_rr", "G7": "stop_distance_pct", "G8": "score", "G3": "avg_traded_value_cr"}
        k = key_map.get(rule_id)
        if k and lv.get(k) is not None:
            try:
                return float(lv[k])
            except (TypeError, ValueError):
                pass
    # 3. gate_evaluations table
    date_s = str(gate_row.get("date", ""))[:10]
    sym = str(gate_row.get("symbol", "")).upper()
    ev = ev_map.get((date_s, sym, rule_id))
    if ev:
        if ev.get("value") is not None:
            try:
                return float(ev["value"])
            except (TypeError, ValueError):
                pass
        obs = ev.get("observed") or {}
        if isinstance(obs, dict):
            obs_key = {
                "G6": "net_rr",
                "G7": "stop_distance_pct",
                "G8": "weighted_total",
                "G3": "avg_traded_value_cr",
            }.get(rule_id)
            if obs_key and obs.get(obs_key) is not None:
                try:
                    return float(obs[obs_key])
                except (TypeError, ValueError):
                    pass
    # 4. Fallback regex on legacy text detail
    for r in gate_row.get("rules") or []:
        if isinstance(r, dict) and r.get("id") == rule_id:
            detail = str(r.get("detail", ""))
            if rule_id == "G3" and ("unreachable" in detail.lower() or "asm/gsm" in detail.lower()):
                return None
            if rule_id == "G3":
                m = re.search(r"₹\s*(\d+(?:\.\d+)?)\s*Cr", detail)
                if m:
                    return float(m.group(1))
            m = _NUM_RE.search(detail)
            if m:
                try:
                    return float(m.group(1))
                except ValueError:
                    return None
    return None


def analyze_sensitivity(
    gate_results: list[dict[str, Any]] | None = None,
    *,
    gate_evaluations: list[dict[str, Any]] | None = None,
    min_rr: float = 2.0,
    min_score: float = 3.5,
    max_stop_pct: float = 8.0,
    min_avg_traded_value_cr: float = 5.0,
) -> dict[str, Any]:
    """
    Compute distributions and counterfactual pass counts across threshold steps for:
      - G6 (net R:R >= min_rr)
      - G8 (scorecard >= min_score)
      - G7 (0 < stop_distance_pct <= max_stop_pct)
      - G3 (avg_traded_value_cr >= min_avg_traded_value_cr)

    Monotonicity guarantee: loosening a threshold never reduces rule passes or all-rule passes.
    """
    gr_rows = list(gate_results or [])
    ev_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for ev in gate_evaluations or []:
        key = (str(ev.get("date", ""))[:10], str(ev.get("symbol", "")).upper(), str(ev.get("gate_id", "")))
        ev_map[key] = ev

    specs = [
        {
            "rule_id": "G6",
            "label": "Net R:R (MIN_RR)",
            "direction": "ge",
            "current": round(float(min_rr), 2),
            "steps": sorted({round(max(0.5, min_rr - 0.5), 2), round(max(0.5, min_rr - 0.25), 2), round(min_rr, 2), round(min_rr + 0.25, 2)}),
        },
        {
            "rule_id": "G8",
            "label": "Scorecard (MIN_SCORE)",
            "direction": "ge",
            "current": round(float(min_score), 2),
            "steps": sorted({round(max(1.0, min_score - 0.5), 2), round(max(1.0, min_score - 0.25), 2), round(min_score, 2), round(min(5.0, min_score + 0.25), 2)}),
        },
        {
            "rule_id": "G7",
            "label": "Stop distance %",
            "direction": "le_pos",
            "current": round(float(max_stop_pct), 2),
            "steps": sorted({round(max(2.0, max_stop_pct - 2.0), 2), round(max_stop_pct, 2), round(max_stop_pct + 2.0, 2), round(max_stop_pct + 4.0, 2)}),
        },
        {
            "rule_id": "G3",
            "label": "20D Avg Traded Value (₹ Cr)",
            "direction": "ge",
            "current": round(float(min_avg_traded_value_cr), 2),
            "steps": sorted({round(max(1.0, min_avg_traded_value_cr - 2.5), 2), round(min_avg_traded_value_cr, 2), round(min_avg_traded_value_cr + 2.5, 2), round(min_avg_traded_value_cr + 5.0, 2)}),
        },
    ]

    rules_out: dict[str, dict[str, Any]] = {}
    for spec in specs:
        rid = spec["rule_id"]
        direction = spec["direction"]
        vals: list[float] = []
        row_pairs: list[tuple[dict[str, Any], float | None]] = []
        for g in gr_rows:
            v = _extract_rule_value(g, rid, ev_map)
            row_pairs.append((g, v))
            if v is not None:
                vals.append(v)

        table: list[dict[str, Any]] = []
        for thr in spec["steps"]:
            pass_rule = 0
            pass_all = 0
            for g, v in row_pairs:
                failing = set(g.get("failing_rules") or [])
                other_failed = bool(failing - {rid})
                if v is None:
                    ok = rid not in failing
                elif direction == "ge":
                    ok = v >= thr
                else:
                    ok = 0.0 < v <= thr
                if ok:
                    pass_rule += 1
                    if not other_failed:
                        pass_all += 1
            table.append({
                "threshold": thr,
                "is_current": abs(thr - spec["current"]) < 1e-6,
                "pass_rule": pass_rule,
                "pass_all": pass_all,
                "total": len(gr_rows),
            })

        rules_out[rid] = {
            "rule_id": rid,
            "label": spec["label"],
            "direction": direction,
            "current_threshold": spec["current"],
            "distribution": _distribution(vals),
            "steps": table,
            "note": "Information only — never changes a trading rule.",
        }

    return {
        "total_evaluations": len(gr_rows),
        "rules": rules_out,
    }
