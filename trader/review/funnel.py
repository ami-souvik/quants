"""
Purpose: Module A — Daily and weekly pipeline funnel analysis with conversion rates and biggest drop.
Reads: run_funnel rows (preferred), optional fallback rows from run_context / watchlist_entries / gate_results / pending_orders.
Writes: none (pure deterministic transform).
Docs: docs/13-weekly-review.md, docs/12-evaluation.md
"""
from __future__ import annotations

from typing import Any

STAGES = (
    ("scanned", "Scanned"),
    ("candidates", "Candidates"),
    ("researched", "Researched"),
    ("pm_buy", "PM BUY Proposals"),
    ("passed_score", "Passed Score (G8)"),
    ("gate_evaluated", "Gate Evaluated"),
    ("gate_passed", "Gate Passed"),
    ("queued", "Queued"),
    ("filled", "Filled"),
    ("expired", "Expired"),
    ("closed", "Closed"),
)


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round((num / den) * 100.0, 1)


def analyze_funnel(
    *,
    run_funnel_rows: list[dict[str, Any]] | None = None,
    gate_results: list[dict[str, Any]] | None = None,
    pending_orders: list[dict[str, Any]] | None = None,
    closed_positions_in_week: list[dict[str, Any]] | None = None,
    run_context_rows: list[dict[str, Any]] | None = None,
    watchlist_rows: list[dict[str, Any]] | None = None,
    recorded_since_note: str | None = None,
) -> dict[str, Any]:
    """
    Build per-day and weekly funnel totals, stage-to-stage conversion percentages,
    and identify the single biggest drop-off stage.
    """
    rf_rows = list(run_funnel_rows or [])
    gr_rows = list(gate_results or [])
    po_rows = list(pending_orders or [])
    rc_rows = list(run_context_rows or [])
    wl_rows = list(watchlist_rows or [])
    closed_week = list(closed_positions_in_week or [])

    source = "run_funnel" if rf_rows else ("backfill" if (rc_rows or gr_rows or wl_rows) else "empty")
    per_day: list[dict[str, Any]] = []

    if rf_rows:
        for r in sorted(rf_rows, key=lambda x: str(x.get("run_date", ""))):
            day_str = str(r.get("run_date", ""))[:10]
            day_gr = [g for g in gr_rows if str(g.get("date", ""))[:10] == day_str]
            passed_score = _count_passed_rule(day_gr, "G8")
            per_day.append({
                "date": day_str,
                "scanned": int(r.get("universe_symbols_with_bars") or 0),
                "candidates": int(r.get("scan_candidates") or 0),
                "researched": int(r.get("researched") or 0),
                "research_failed": int(r.get("research_failed") or 0),
                "skipped_budget": int(r.get("skipped_budget") or 0),
                "pm_buy": int(r.get("pm_buy") or 0),
                "pm_hold": int(r.get("pm_hold") or 0),
                "pm_other": int(r.get("pm_other") or 0),
                "passed_score": passed_score,
                "gate_evaluated": int(r.get("gate_evaluated") or 0),
                "gate_passed": int(r.get("gate_passed") or 0),
                "queued": int(r.get("queued") or 0),
                "filled": int(r.get("orders_filled") or 0),
                "expired": int(r.get("orders_expired") or 0),
                "closed": sum(1 for p in closed_week if str(p.get("exit_date", ""))[:10] == day_str),
            })
    else:
        # Backfill best-effort from run_context, gate_results, watchlist_entries, pending_orders
        all_dates = sorted({
            *[str(r.get("date", ""))[:10] for r in rc_rows if r.get("date")],
            *[str(g.get("date", ""))[:10] for g in gr_rows if g.get("date")],
            *[str(w.get("date", ""))[:10] for w in wl_rows if w.get("date")],
            *[str(p.get("created_date", ""))[:10] for p in po_rows if p.get("created_date")],
        })
        rc_by_date = {str(r.get("date", ""))[:10]: r for r in rc_rows}
        for d in all_dates:
            rc_f = (rc_by_date.get(d, {}) or {}).get("funnel") or {}
            day_gr = [g for g in gr_rows if str(g.get("date", ""))[:10] == d]
            day_wl = [w for w in wl_rows if str(w.get("date", ""))[:10] == d]
            day_po = [p for p in po_rows if str(p.get("created_date", ""))[:10] == d]
            scanned = int(rc_f.get("scanned") or 0)
            cands = int(rc_f.get("candidates") or len(day_wl) or len(day_gr))
            researched = int(rc_f.get("researched") or len(day_gr))
            pm_buy = int(rc_f.get("buy_proposals") or _count_pm_buy_from_gates(day_gr))
            gate_eval = int(rc_f.get("gated_candidates") or len(day_gr))
            gate_pass = int(rc_f.get("passed_all_gates") or sum(1 for g in day_gr if g.get("outcome") == "QUEUED"))
            queued = int(rc_f.get("queued") or len(day_po))
            filled = sum(1 for p in day_po if str(p.get("status", "")).upper() == "FILLED")
            expired = sum(1 for p in day_po if str(p.get("status", "")).upper() == "EXPIRED")
            per_day.append({
                "date": d,
                "scanned": scanned,
                "candidates": cands,
                "researched": researched,
                "research_failed": 0,
                "skipped_budget": 0,
                "pm_buy": pm_buy,
                "pm_hold": max(0, researched - pm_buy) if researched else 0,
                "pm_other": 0,
                "passed_score": _count_passed_rule(day_gr, "G8"),
                "gate_evaluated": gate_eval,
                "gate_passed": gate_pass,
                "queued": queued,
                "filled": filled,
                "expired": expired,
                "closed": sum(1 for p in closed_week if str(p.get("exit_date", ""))[:10] == d),
            })

    totals = {
        key: sum(int(d.get(key) or 0) for d in per_day)
        for key in (
            "scanned", "candidates", "researched", "research_failed",
            "skipped_budget", "pm_buy", "pm_hold", "pm_other",
            "passed_score", "gate_evaluated", "gate_passed",
            "queued", "filled", "expired", "closed",
        )
    }
    if not per_day and closed_week:
        totals["closed"] = len(closed_week)

    # Order-level conversions across the main linear pipeline
    linear_stages = [
        ("scanned", totals["scanned"]),
        ("candidates", totals["candidates"]),
        ("researched", totals["researched"]),
        ("pm_buy", totals["pm_buy"]),
        ("gate_evaluated", totals["gate_evaluated"]),
        ("gate_passed", totals["gate_passed"]),
        ("queued", totals["queued"]),
        ("filled", totals["filled"]),
        ("closed", totals["closed"]),
    ]
    stages_out: list[dict[str, Any]] = []
    conversions: list[dict[str, Any]] = []
    biggest_drop: dict[str, Any] | None = None

    for idx, (key, label) in enumerate(STAGES):
        val = totals.get(key, 0)
        prev_val = totals.get(STAGES[idx - 1][0], 0) if idx > 0 else val
        conv = _pct(val, prev_val) if idx > 0 and prev_val > 0 else None
        stages_out.append({
            "key": key,
            "label": label,
            "count": val,
            "conversion_from_prev_pct": conv,
        })

    # Find biggest collapse on the core execution funnel (excluding scanned->candidates natural selectivity)
    core_pairs = [
        ("candidates", "researched"),
        ("researched", "pm_buy"),
        ("gate_evaluated", "gate_passed"),
        ("gate_passed", "queued"),
        ("queued", "filled"),
    ]
    for src_k, dst_k in core_pairs:
        s_val = totals[src_k]
        d_val = totals[dst_k]
        if s_val <= 0:
            continue
        drop_cnt = max(0, s_val - d_val)
        drop_pct = round((drop_cnt / s_val) * 100.0, 1)
        conv_pct = round((d_val / s_val) * 100.0, 1)
        conversions.append({
            "from": src_k,
            "to": dst_k,
            "from_count": s_val,
            "to_count": d_val,
            "conversion_pct": conv_pct,
            "drop_count": drop_cnt,
            "drop_pct": drop_pct,
        })
        if biggest_drop is None or (drop_pct, drop_cnt) > (biggest_drop["drop_pct"], biggest_drop["drop_count"]):
            biggest_drop = {
                "from": src_k,
                "to": dst_k,
                "from_count": s_val,
                "to_count": d_val,
                "drop_count": drop_cnt,
                "drop_pct": drop_pct,
                "label": f"{src_k} → {dst_k} ({s_val} → {d_val}, -{drop_pct:.0f}%)",
            }

    return {
        "source": source,
        "recorded_note": recorded_since_note if source != "run_funnel" else None,
        "totals": totals,
        "stages": stages_out,
        "conversions": conversions,
        "biggest_drop": biggest_drop,
        "per_day": per_day,
        "linear_counts": {k: v for k, v in linear_stages},
    }


def _count_passed_rule(gate_rows: list[dict[str, Any]], rule_id: str) -> int:
    count = 0
    for g in gate_rows:
        failing = g.get("failing_rules") or []
        rules = g.get("rules") or []
        if rules:
            for r in rules:
                if r.get("id") == rule_id and r.get("passed"):
                    count += 1
                    break
        elif rule_id not in failing:
            count += 1
    return count


def _count_pm_buy_from_gates(gate_rows: list[dict[str, Any]]) -> int:
    count = 0
    for g in gate_rows:
        for r in g.get("rules") or []:
            if r.get("id") == "G9":
                detail = str(r.get("detail", ""))
                if "'BUY'" in detail or '"BUY"' in detail or "BUY" in detail:
                    # Only count majority BUY or unanimous BUY
                    if detail.count("BUY") >= 2:
                        count += 1
                break
    return count
