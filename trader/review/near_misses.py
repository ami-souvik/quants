"""
Purpose: Module D — Near-miss counterfactual replay for candidates failing at most 2 gate rules.
Reads: gate_results (with levels), research_reports (fallback levels), and bhavcopy_bars strictly after decision date.
Writes: none (pure deterministic transform). Every metric is labelled counterfactual, not real P&L.
Docs: docs/13-weekly-review.md, docs/12-evaluation.md, docs/04-autopilot-gate.md
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from trader.ledger.exits import compute_r_multiple, evaluate_exit_bars
from trader.ledger.paper_trade import Position

_ENTRY_SLIPPAGE = 0.0003
_MAX_GAP_PCT = 0.015


def _extract_levels(
    gate_row: dict[str, Any],
    research_map: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, float] | None:
    lv = gate_row.get("levels") or {}
    if not isinstance(lv, dict) or not lv.get("entry_high"):
        date_s = str(gate_row.get("date", ""))[:10]
        sym = str(gate_row.get("symbol", "")).upper()
        rr = research_map.get((date_s, sym)) or {}
        lv = rr.get("levels") or {}
    if not isinstance(lv, dict):
        return None
    try:
        entry_high = float(lv.get("entry_high") or 0.0)
        entry_low = float(lv.get("entry_low") or entry_high)
        stop = float(lv.get("stop_loss") or lv.get("stop") or 0.0)
        target1 = float(lv.get("target1") or lv.get("target") or 0.0)
        horizon_days = int(lv.get("horizon_days") or 15)
    except (TypeError, ValueError):
        return None
    if entry_high <= 0 or stop <= 0 or stop >= entry_high:
        return None
    return {
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop": stop,
        "target1": target1,
        "horizon_days": horizon_days,
    }


def replay_candidate(
    *,
    symbol: str,
    decision_date: str,
    levels: dict[str, float],
    future_bars: list[dict[str, Any]],
    max_horizon_days: int | None = None,
) -> dict[str, Any]:
    """
    Replay a skipped candidate using only bars strictly AFTER `decision_date`:
      1. Next session open applies the open-gap rule (fill_pending_order parity).
      2. Subsequent bars run evaluate_exit_bars (stop-before-target, gap-down stop, time exit).
      3. Forward close returns at +3, +5, +10 trading days.
    """
    # Strict no-lookahead guard: drop any bar on or before decision_date
    bars = sorted(
        [b for b in future_bars if str(b.get("date") or b.get("trade_date", ""))[:10] > decision_date],
        key=lambda b: str(b.get("date") or b.get("trade_date", ""))[:10],
    )
    norm_bars = [
        {
            "date": str(b.get("date") or b.get("trade_date", ""))[:10],
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
        }
        for b in bars
    ]
    if not norm_bars:
        return {"symbol": symbol, "decision_date": decision_date, "status": "NO_DATA"}

    entry_bar = norm_bars[0]
    entry_open = entry_bar["open"]
    entry_high = levels["entry_high"]
    stop = levels["stop"]
    target1 = levels["target1"]
    horizon = int(max_horizon_days or levels.get("horizon_days") or 15)

    # Open-gap rule parity with PaperTradingLedger.fill_pending_order
    if entry_open > entry_high * (1.0 + _MAX_GAP_PCT):
        return {
            "symbol": symbol,
            "decision_date": decision_date,
            "status": "EXPIRED_GAP_ABOVE",
            "entry_date": entry_bar["date"],
            "entry_open": entry_open,
        }
    if entry_open <= stop:
        return {
            "symbol": symbol,
            "decision_date": decision_date,
            "status": "EXPIRED_BELOW_STOP",
            "entry_date": entry_bar["date"],
            "entry_open": entry_open,
        }

    fill_price = round(entry_open * (1.0 + _ENTRY_SLIPPAGE), 4)
    pos = Position(
        ticker=symbol,
        qty=1,
        avg_price=fill_price,
        days_held=0,
        current_price=fill_price,
        stop_loss_price=stop,
        target_price=target1,
        kill_conditions=[],
        entry_date=entry_bar["date"],
        horizon_days=horizon,
        sector="",
    )
    trig = evaluate_exit_bars(pos, norm_bars[:horizon], is_restricted=False)

    if trig is not None:
        exit_price = float(trig.exit_price)
        exit_reason = trig.reason
        exit_date = trig.exit_date
        status = "CLOSED"
    else:
        last_bar = norm_bars[min(len(norm_bars), horizon) - 1]
        exit_price = float(last_bar["close"])
        exit_reason = "OPEN_AT_CUTOFF"
        exit_date = last_bar["date"]
        status = "OPEN"

    r_mult = compute_r_multiple(fill_price, exit_price, stop)

    def _fwd(n_days: int) -> float | None:
        if len(norm_bars) < n_days:
            return None
        close_n = norm_bars[n_days - 1]["close"]
        return round(((close_n - fill_price) / fill_price) * 100.0, 2)

    return {
        "symbol": symbol,
        "decision_date": decision_date,
        "status": status,
        "entry_date": entry_bar["date"],
        "entry_price": fill_price,
        "exit_date": exit_date,
        "exit_price": round(exit_price, 4),
        "exit_reason": exit_reason,
        "r_multiple": r_mult,
        "won": r_mult > 0,
        "fwd_3d_pct": _fwd(3),
        "fwd_5d_pct": _fwd(5),
        "fwd_10d_pct": _fwd(10),
    }


def analyze_near_misses(
    gate_results: list[dict[str, Any]] | None = None,
    *,
    research_reports: list[dict[str, Any]] | None = None,
    future_bars_by_symbol: dict[str, list[dict[str, Any]]] | None = None,
    max_failing_rules: int = 2,
    min_actionable_sample: int = 20,
) -> dict[str, Any]:
    """
    Replay skipped candidates that failed 1..max_failing_rules and aggregate
    counterfactual performance per failing rule. Always labelled counterfactual.
    """
    gr_rows = list(gate_results or [])
    bars_map = {k.upper(): v for k, v in (future_bars_by_symbol or {}).items()}
    research_map = {
        (str(r.get("date", ""))[:10], str(r.get("symbol", "")).upper()): r
        for r in (research_reports or [])
    }

    replays: list[dict[str, Any]] = []
    skipped_missing_levels = 0
    by_rule: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for g in gr_rows:
        failing = list(g.get("failing_rules") or [])
        if not failing or len(failing) > max_failing_rules:
            continue
        date_s = str(g.get("date", ""))[:10]
        sym = str(g.get("symbol", "")).upper()
        levels = _extract_levels(g, research_map)
        if levels is None:
            skipped_missing_levels += 1
            continue

        result = replay_candidate(
            symbol=sym,
            decision_date=date_s,
            levels=levels,
            future_bars=bars_map.get(sym, []),
        )
        result["failing_rules"] = failing
        replays.append(result)
        for rid in set(failing):
            by_rule[rid].append(result)

    cohorts: list[dict[str, Any]] = []
    for rid in sorted(by_rule.keys()):
        items = by_rule[rid]
        resolved = [x for x in items if x.get("status") in ("CLOSED", "OPEN") and x.get("r_multiple") is not None]
        n = len(resolved)
        wins = sum(1 for x in resolved if x.get("won"))
        avg_r = round(sum(float(x["r_multiple"]) for x in resolved) / n, 2) if n > 0 else None

        def _avg_fwd(key: str) -> float | None:
            vals = [float(x[key]) for x in resolved if x.get(key) is not None]
            return round(sum(vals) / len(vals), 2) if vals else None

        cohorts.append({
            "rule_id": rid,
            "candidates_count": len(items),
            "sample_size": n,
            "expired_count": sum(1 for x in items if str(x.get("status", "")).startswith("EXPIRED")),
            "no_data_count": sum(1 for x in items if x.get("status") == "NO_DATA"),
            "hit_rate_pct": round((wins / n) * 100.0, 1) if n > 0 else None,
            "avg_r": avg_r,
            "fwd_3d_pct": _avg_fwd("fwd_3d_pct"),
            "fwd_5d_pct": _avg_fwd("fwd_5d_pct"),
            "fwd_10d_pct": _avg_fwd("fwd_10d_pct"),
            "too_few_to_act": n < min_actionable_sample,
            "note": "too few to act on" if n < min_actionable_sample else "counterfactual, not real P&L",
        })

    return {
        "label": "counterfactual, not real P&L",
        "max_failing_rules": max_failing_rules,
        "min_actionable_sample": min_actionable_sample,
        "total_near_misses": len(replays),
        "skipped_missing_levels": skipped_missing_levels,
        "cohorts": cohorts,
        "replays": replays[:50],
    }
