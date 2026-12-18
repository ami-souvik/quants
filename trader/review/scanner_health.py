"""
Purpose: Modules F & G — Scanner quality diagnostics and data/infrastructure health by day.
Reads: watchlist_entries, gate_results, run_funnel, bhavcopy_ingest_log, daily_reports, alerts.
Writes: none (pure deterministic transform).
Docs: docs/13-weekly-review.md, docs/03-daily-flow.md
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from trader.discovery.calendar import is_nse_holiday

MIN_BHAVCOPY_SYMBOLS = 492


def expected_trading_days(start_date: str, end_date: str) -> list[str]:
    """Return weekday non-holiday dates in [start_date, end_date]."""
    try:
        cur = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError:
        return []
    days: list[str] = []
    while cur <= end:
        iso = cur.isoformat()
        if cur.weekday() < 5 and not is_nse_holiday(iso):
            days.append(iso)
        cur += timedelta(days=1)
    return days


def analyze_scanner_quality(
    watchlist_rows: list[dict[str, Any]] | None = None,
    *,
    gate_results: list[dict[str, Any]] | None = None,
    run_funnel_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Module F: trigger mix, already-ran share, repeats, sector concentration, delivery %, gate reach."""
    wl = list(watchlist_rows or [])
    gr = list(gate_results or [])
    rf = list(run_funnel_rows or [])

    trigger_mix: Counter[str] = Counter()
    sector_counts: Counter[str] = Counter()
    sym_days: dict[str, set[str]] = {}
    already_ran_count = 0
    deliv_values: list[float] = []

    for row in wl:
        sym = str(row.get("symbol", "")).upper()
        day_s = str(row.get("date", ""))[:10]
        if sym and day_s:
            sym_days.setdefault(sym, set()).add(day_s)
        if row.get("already_ran"):
            already_ran_count += 1
        sec = str(row.get("sector") or "Unknown")
        sector_counts[sec] += 1

        tl = str(row.get("trigger") or "").lower()
        if "breakout" in tl:
            trigger_mix["breakout"] += 1
        elif "volume surge" in tl:
            trigger_mix["volume_surge"] += 1
        elif "news catalyst" in tl:
            trigger_mix["news_catalyst"] += 1
        elif "fallback" in tl:
            trigger_mix["fallback_seed"] += 1
        else:
            trigger_mix["other"] += 1

        if row.get("deliv_pct") is not None:
            try:
                deliv_values.append(float(row["deliv_pct"]))
            except (TypeError, ValueError):
                pass
        else:
            # Parse optional "... · 52% deliv" marker from trigger text
            import re
            m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*deliv", tl)
            if m:
                deliv_values.append(float(m.group(1)))

    if not trigger_mix and rf:
        for r in rf:
            tb = r.get("scan_trigger_breakdown") or {}
            if isinstance(tb, dict):
                for k, v in tb.items():
                    trigger_mix[str(k)] += int(v or 0)

    total_candidates = len(wl)
    repeats = [
        {"symbol": sym, "days": len(days)}
        for sym, days in sorted(sym_days.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        if len(days) > 1
    ]
    top_sectors = [
        {"sector": sec, "count": cnt, "share_pct": round((cnt / total_candidates) * 100.0, 1) if total_candidates else 0.0}
        for sec, cnt in sector_counts.most_common(5)
    ]
    gate_keys = {(str(g.get("date", ""))[:10], str(g.get("symbol", "")).upper()) for g in gr}
    reached_gate = len(gate_keys)
    reach_pct = round((reached_gate / total_candidates) * 100.0, 1) if total_candidates > 0 else 0.0

    return {
        "total_candidates": total_candidates,
        "unique_symbols": len(sym_days),
        "trigger_mix": dict(trigger_mix),
        "already_ran_count": already_ran_count,
        "already_ran_pct": round((already_ran_count / total_candidates) * 100.0, 1) if total_candidates > 0 else 0.0,
        "repeats": repeats,
        "repeat_count": len(repeats),
        "sector_concentration": top_sectors,
        "avg_deliv_pct": round(sum(deliv_values) / len(deliv_values), 1) if deliv_values else None,
        "reached_gate_count": reached_gate,
        "reached_gate_pct": reach_pct,
    }


def analyze_data_health(
    *,
    week_start: str,
    week_end: str,
    run_funnel_rows: list[dict[str, Any]] | None = None,
    ingest_logs: list[dict[str, Any]] | None = None,
    daily_reports: list[dict[str, Any]] | None = None,
    alerts: list[dict[str, Any]] | None = None,
    expected_days: list[str] | None = None,
) -> dict[str, Any]:
    """Module G: per-day bars coverage vs 492 min, source, fallbacks, DATA_STALE, UNKNOWN counts, missed runs, alerts."""
    rf_by_date = {str(r.get("run_date", ""))[:10]: r for r in (run_funnel_rows or [])}
    il_by_date = {str(r.get("trade_date", ""))[:10]: r for r in (ingest_logs or [])}
    dr_by_date = {str(r.get("run_date", ""))[:10]: r for r in (daily_reports or [])}
    alert_rows = list(alerts or [])

    exp_days = list(expected_days) if expected_days is not None else expected_trading_days(week_start, week_end)
    all_days = sorted(set(exp_days) | set(rf_by_date.keys()) | set(dr_by_date.keys()))

    per_day: list[dict[str, Any]] = []
    missed_days: list[str] = []
    stale_events = 0
    asm_unknown_total = 0
    event_unknown_total = 0
    fallback_days = 0

    for d in all_days:
        rf = rf_by_date.get(d) or {}
        il = il_by_date.get(d) or {}
        dr = dr_by_date.get(d) or {}
        flags = rf.get("data_flags") if isinstance(rf.get("data_flags"), dict) else {}

        completed = bool(rf or dr)
        if d in exp_days and not completed:
            missed_days.append(d)

        bars = rf.get("universe_symbols_with_bars")
        if bars is None and il.get("universe_count") is not None:
            bars = int(il["universe_count"])
        source = rf.get("bhavcopy_source") or il.get("source") or ("missing" if not completed else "unknown")
        if "yfinance" in str(source).lower() or flags.get("used_yfinance_fallback"):
            fallback_days += 1

        asm_u = int(flags.get("asm_unknown_count") or 0)
        evt_u = int(flags.get("event_unknown_count") or 0)
        asm_unknown_total += asm_u
        event_unknown_total += evt_u

        day_stale = bool(flags.get("stale_data")) or any(
            str(a.get("kind", "")).upper() == "DATA_STALE" and str(a.get("created_at", ""))[:10] == d
            for a in alert_rows
        )
        if day_stale:
            stale_events += 1

        dur = rf.get("duration_seconds")
        if dur is None and dr.get("duration_seconds") is not None:
            dur = float(dr["duration_seconds"])

        per_day.append({
            "date": d,
            "expected": d in exp_days,
            "completed": completed,
            "universe_symbols_with_bars": int(bars) if bars is not None else None,
            "meets_min_coverage": (int(bars) >= MIN_BHAVCOPY_SYMBOLS) if bars is not None else False,
            "bhavcopy_source": str(source),
            "used_fallback": "yfinance" in str(source).lower() or bool(flags.get("used_yfinance_fallback")),
            "stale_data": day_stale,
            "asm_unknown_count": asm_u,
            "event_unknown_count": evt_u,
            "duration_seconds": round(float(dur), 1) if dur is not None else None,
            "run_errors_count": len(dr.get("run_errors") or []) if dr else int(flags.get("run_errors_count") or 0),
        })

    alerts_sent = sum(1 for a in alert_rows if a.get("delivered"))
    alerts_failed = sum(1 for a in alert_rows if (not a.get("delivered")) and a.get("error"))
    data_stale_alerts = sum(1 for a in alert_rows if str(a.get("kind", "")).upper() == "DATA_STALE")

    return {
        "min_symbol_threshold": MIN_BHAVCOPY_SYMBOLS,
        "expected_trading_days": len(exp_days),
        "completed_days": sum(1 for d in per_day if d["expected"] and d["completed"]),
        "missed_days": missed_days,
        "stale_events": max(stale_events, data_stale_alerts),
        "fallback_days": fallback_days,
        "asm_unknown_total": asm_unknown_total,
        "event_unknown_total": event_unknown_total,
        "alerts_total": len(alert_rows),
        "alerts_sent": alerts_sent,
        "alerts_failed": alerts_failed,
        "per_day": per_day,
    }
