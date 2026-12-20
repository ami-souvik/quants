"""
Purpose: Weekly diagnostic review entry point (10:13 IST Saturday).
Reads: closed/open positions, trades, nav_history, run_funnel, gate_results, gate_evaluations,
       research_reports, watchlist_entries, pending_orders, alerts, daily_reports, bhavcopy_bars,
       run_context, profile, rule_overrides, previous weekly_reports.
Writes: weekly_reports (upsert), lessons (idempotent by hash), rule_proposals (idempotent by hash).
Emits: WEEKLY_REVIEW (or RUN_FAILED on fatal DB read error).
Docs: docs/13-weekly-review.md, docs/12-evaluation.md, docs/06-alerts.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from trader.alerts.slack import AlertEvent, send
from trader.config.rules import get_effective_rules
from trader.config.settings import get_settings
from trader.review.agents import analyze_agents
from trader.review.analyzer import (
    compute_review_stats,
    generate_rule_proposals,
    generate_structured_lessons,
)
from trader.review.blockers import analyze_blockers
from trader.review.config_diff import build_config_snapshot, diff_configs
from trader.review.findings import generate_findings
from trader.review.funnel import analyze_funnel
from trader.review.near_misses import analyze_near_misses
from trader.review.portfolio import analyze_evaluation_clock, analyze_performance
from trader.review.regime import analyze_regime
from trader.review.renderer import (
    build_headline_verdict,
    maybe_generate_narrative,
    render_report_md,
)
from trader.review.scanner_health import analyze_data_health, analyze_scanner_quality
from trader.review.sensitivity import analyze_sensitivity
from trader.storage import postgres

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def _safe_read(label: str, fn, default):
    try:
        return fn()
    except Exception as exc:
        logger.warning("Weekly review %s read failed (non-fatal): %s", label, exc)
        return default


def _compute_week_window(week_ending_str: str | None = None) -> tuple[str, str, str]:
    """Return (week_start, week_end, run_date) ISO dates for the given week-ending date."""
    if week_ending_str:
        end_dt = date.fromisoformat(week_ending_str.strip())
    else:
        env_end = os.environ.get("WEEK_END", "").strip()
        end_dt = date.fromisoformat(env_end) if env_end else datetime.now(IST).date()
    start_dt = end_dt - timedelta(days=end_dt.weekday())
    return start_dt.isoformat(), end_dt.isoformat(), end_dt.isoformat()


def _lesson_hash(week_start: str, text: str) -> str:
    return hashlib.sha256(f"{week_start}:{text.strip()}".encode("utf-8")).hexdigest()[:32]


def _proposal_hash(week_start: str, prop: dict[str, Any]) -> str:
    key = prop.get("key", "")
    cur = prop.get("current_value", "")
    nxt = prop.get("proposed_value", "")
    return hashlib.sha256(f"{week_start}:{key}:{cur}:{nxt}".encode("utf-8")).hexdigest()[:32]


def build_weekly_report(
    *,
    week_start: str,
    week_end: str,
    closed_positions: list[dict[str, Any]],
    open_positions: list[dict[str, Any]] | None = None,
    trades: list[dict[str, Any]] | None = None,
    nav_history: list[dict[str, Any]] | None = None,
    gate_results: list[dict[str, Any]] | None = None,
    gate_evaluations: list[dict[str, Any]] | None = None,
    run_funnel_rows: list[dict[str, Any]] | None = None,
    research_reports: list[dict[str, Any]] | None = None,
    watchlist_rows: list[dict[str, Any]] | None = None,
    pending_orders: list[dict[str, Any]] | None = None,
    alerts: list[dict[str, Any]] | None = None,
    daily_reports: list[dict[str, Any]] | None = None,
    run_context_rows: list[dict[str, Any]] | None = None,
    ingest_logs: list[dict[str, Any]] | None = None,
    future_bars_by_symbol: dict[str, list[dict[str, Any]]] | None = None,
    regime_bars: list[dict[str, Any]] | None = None,
    prev_weekly_report: dict[str, Any] | None = None,
    prev_lessons: list[str] | None = None,
    profile: dict[str, Any] | None = None,
    overrides: dict[str, str] | None = None,
    settings=None,
    expected_days: list[str] | None = None,
    git_sha: str | None = None,
) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    """
    Pure deterministic orchestrator over modules A..K, findings engine,
    proposal generator, and lessons selector.
    Returns (report_dict, lessons_list, proposals_list).
    """
    cfg = settings or get_settings()
    rules = get_effective_rules(profile=profile, overrides=overrides, settings=cfg)

    closed_in_week = [
        p for p in closed_positions
        if week_start <= str(p.get("exit_date") or "")[:10] <= week_end
    ]

    stats = compute_review_stats(closed_positions, gate_results=gate_results)
    funnel = analyze_funnel(
        run_funnel_rows=run_funnel_rows,
        gate_results=gate_results,
        pending_orders=pending_orders,
        closed_positions_in_week=closed_in_week,
        run_context_rows=run_context_rows,
        watchlist_rows=watchlist_rows,
        recorded_since_note="run_funnel not recorded before migration 007; showing best-effort backfill.",
    )
    prev_blockers = (prev_weekly_report or {}).get("blockers") if prev_weekly_report else None
    blockers = analyze_blockers(
        gate_results=gate_results,
        gate_evaluations=gate_evaluations,
        prev_blockers=prev_blockers,
    )
    sensitivity = analyze_sensitivity(
        gate_results=gate_results,
        gate_evaluations=gate_evaluations,
        min_rr=rules.min_rr,
        min_score=rules.min_score,
        max_stop_pct=rules.max_stop_pct * 100.0,
        min_avg_traded_value_cr=rules.min_avg_traded_value_cr,
    )
    near_misses = analyze_near_misses(
        gate_results=gate_results,
        research_reports=research_reports,
        future_bars_by_symbol=future_bars_by_symbol,
    )
    agents = analyze_agents(
        research_reports=research_reports,
        run_funnel_rows=run_funnel_rows,
        min_score=rules.min_score,
    )
    scanner = analyze_scanner_quality(
        watchlist_rows=watchlist_rows,
        gate_results=gate_results,
        run_funnel_rows=run_funnel_rows,
    )
    data_health = analyze_data_health(
        week_start=week_start,
        week_end=week_end,
        run_funnel_rows=run_funnel_rows,
        ingest_logs=ingest_logs,
        daily_reports=daily_reports,
        alerts=alerts,
        expected_days=expected_days,
    )
    regime = analyze_regime(
        nav_history=nav_history,
        universe_bars=regime_bars,
    )
    performance = analyze_performance(
        closed_positions=closed_positions,
        open_positions=open_positions,
        nav_history=nav_history,
        trades=trades,
        week_start=week_start,
        week_end=week_end,
        capital_inr=rules.capital_inr,
    )
    eval_clock = analyze_evaluation_clock(
        closed_positions=closed_positions,
        nav_history=nav_history,
        as_of_date=week_end,
    )
    config_snapshot = build_config_snapshot(
        rules, cfg, overrides=overrides, git_sha=git_sha
    )
    prev_cfg = (prev_weekly_report or {}).get("config_snapshot") if prev_weekly_report else None
    config_diff = diff_configs(config_snapshot, prev_cfg)

    findings, engineering_actions = generate_findings(
        funnel=funnel,
        blockers=blockers,
        sensitivity=sensitivity,
        near_misses=near_misses,
        agents=agents,
        data_health=data_health,
        regime=regime,
        performance=performance,
        eval_clock=eval_clock,
        config_diff=config_diff,
        pending_orders=pending_orders,
    )

    proposals = generate_rule_proposals(
        stats,
        current_min_rr=rules.min_rr,
        current_min_score=rules.min_score,
        current_event_window_days=rules.event_window_days,
        current_stop_method=rules.stop_method,
        near_misses=near_misses,
        blockers=blockers,
    )
    lessons = generate_structured_lessons(
        stats,
        findings=findings,
        prev_lessons=prev_lessons,
    )

    report: dict[str, Any] = {
        "week_start": week_start,
        "week_end": week_end,
        "version": "2.0",
        "status": "COMPLETE",
        "stats": stats.as_dict(),
        "funnel": funnel,
        "blockers": blockers,
        "sensitivity": sensitivity,
        "near_misses": near_misses,
        "agents": agents,
        "scanner": scanner,
        "data_health": data_health,
        "regime": regime,
        "performance": performance,
        "eval_clock": eval_clock,
        "config_snapshot": config_snapshot,
        "config_diff": config_diff,
        "findings": findings,
        "engineering_actions": engineering_actions,
        "proposals": proposals,
        "lessons": lessons,
        "narrative": None,
    }
    report["verdict"] = build_headline_verdict(report)
    report["report_md"] = render_report_md(report)
    return report, lessons, proposals


def _build_mock_week_inputs(week_start: str, week_end: str) -> dict[str, Any]:
    """Produce deterministic offline mock-week inputs when IS_MOCK=true and DB is empty."""
    d1 = week_start
    d2 = (date.fromisoformat(week_start) + timedelta(days=1)).isoformat()
    return {
        "closed_positions": [],
        "open_positions": [],
        "trades": [],
        "nav_history": [
            {"date": d1, "nav_inr": 1_000_000.0, "cash_inr": 1_000_000.0, "drawdown_pct": 0.0, "nifty50_close": 24000.0},
            {"date": d2, "nav_inr": 1_000_000.0, "cash_inr": 1_000_000.0, "drawdown_pct": 0.0, "nifty50_close": 24120.0},
        ],
        "run_funnel_rows": [
            {
                "run_date": d1,
                "universe_symbols_with_bars": 500,
                "bars_coverage_pct": 100.0,
                "bhavcopy_source": "mock",
                "scan_candidates": 4,
                "scan_trigger_breakdown": {"breakout": 3, "volume_surge": 1},
                "researched": 4,
                "research_failed": 0,
                "skipped_budget": 0,
                "pm_buy": 2,
                "pm_hold": 2,
                "pm_other": 0,
                "llm_fallback_count": 0,
                "gate_evaluated": 4,
                "gate_passed": 0,
                "queued": 0,
                "orders_filled": 0,
                "orders_expired": 0,
                "llm_cost_usd": 0.02,
                "duration_seconds": 12.5,
                "data_flags": {"stale_data": False, "asm_unknown_count": 0, "event_unknown_count": 0},
            },
        ],
        "gate_results": [
            {
                "date": d1,
                "symbol": "TCS",
                "outcome": "SKIPPED",
                "failing_rules": ["G6"],
                "rule_causes": {"G6": "strategy"},
                "structured_rules": [{"id": "G6", "passed": False, "value": 1.4, "threshold": 2.0, "cause": "strategy"}],
                "levels": {"entry_low": 3800, "entry_high": 3850, "stop_loss": 3700, "target1": 4060, "qty": 10, "net_rr": 1.4, "stop_distance_pct": 3.9, "avg_traded_value_cr": 1200, "score": 3.8},
            },
            {
                "date": d1,
                "symbol": "INFY",
                "outcome": "SKIPPED",
                "failing_rules": ["G6", "G8"],
                "rule_causes": {"G6": "strategy", "G8": "strategy"},
                "structured_rules": [
                    {"id": "G6", "passed": False, "value": 1.6, "threshold": 2.0, "cause": "strategy"},
                    {"id": "G8", "passed": False, "value": 3.2, "threshold": 3.5, "cause": "strategy"},
                ],
                "levels": {"entry_low": 1500, "entry_high": 1520, "stop_loss": 1460, "target1": 1615, "qty": 20, "net_rr": 1.6, "stop_distance_pct": 3.9, "avg_traded_value_cr": 900, "score": 3.2},
            },
        ],
        "research_reports": [],
        "watchlist_rows": [],
        "pending_orders": [],
        "alerts": [],
        "daily_reports": [],
        "run_context_rows": [],
        "ingest_logs": [],
        "future_bars_by_symbol": {
            "TCS": [{"date": d2, "open": 3840, "high": 4080, "low": 3830, "close": 4050}],
            "INFY": [{"date": d2, "open": 1515, "high": 1530, "low": 1450, "close": 1470}],
        },
        "regime_bars": [],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Quants Weekly Diagnostic Review")
    parser.add_argument("--week-ending", dest="week_ending", default=None, help="Week ending date YYYY-MM-DD")
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help="Print report JSON & Markdown without DB writes or Slack")
    args = parser.parse_args(argv if argv is not None else [])

    raw = os.environ.get("PAPER_TRADING_MODE", "true").lower()
    if raw not in ("1", "true", "yes"):
        logger.critical("PAPER_TRADING_MODE must be true. Aborting.")
        return 1

    week_start, week_end, run_date = _compute_week_window(args.week_ending)
    settings = get_settings()

    if args.dry_run and settings.is_mock:
        mock_in = _build_mock_week_inputs(week_start, week_end)
        report, _, _ = build_weekly_report(
            week_start=week_start,
            week_end=week_end,
            settings=settings,
            **mock_in,
        )
        print(report["report_md"])
        print("\n--- REPORT JSON ---")
        print(json.dumps(report, indent=2, default=str))
        return 0

    if not args.dry_run:
        with postgres.advisory_lock("weekly_review") as acquired:
            if not acquired:
                logger.info("Another weekly_review holds the advisory lock — exiting cleanly.")
                return 0
            return _run_weekly_review(args, week_start, week_end, run_date, settings)
    return _run_weekly_review(args, week_start, week_end, run_date, settings)


def _run_weekly_review(args, week_start: str, week_end: str, run_date: str, settings) -> int:
    try:
        closed = postgres.get_closed_positions()
        profile = postgres.get_profile()
        overrides = postgres.get_rule_overrides()
    except Exception as exc:
        logger.warning("Weekly review DB read failed: %s", exc)
        if not args.dry_run:
            send(AlertEvent(
                kind="RUN_FAILED",
                severity="URGENT",
                run_date=run_date,
                payload={"job": "weekly_review", "error": str(exc)},
            ))
        return 1

    gate_results = _safe_read("gate_results", lambda: postgres.get_gate_results_since(week_start, week_end), [])
    gate_evaluations = _safe_read("gate_evaluations", lambda: postgres.get_gate_evaluations_range(week_start, week_end), [])
    run_funnel_rows = _safe_read("run_funnel", lambda: postgres.get_run_funnel_range(week_start, week_end), [])
    research_reports = _safe_read("research_reports", lambda: postgres.get_research_reports_range(week_start, week_end), [])
    watchlist_rows = _safe_read("watchlist_entries", lambda: postgres.get_watchlist_range(week_start, week_end), [])
    pending_orders = _safe_read("pending_orders", lambda: postgres.get_pending_orders_range(week_start, week_end), [])
    alerts = _safe_read("alerts", lambda: postgres.get_alerts_range(week_start, week_end), [])
    daily_reports = _safe_read("daily_reports", lambda: postgres.get_daily_reports_range(week_start, week_end), [])
    run_context_rows = _safe_read("run_context", lambda: postgres.get_run_contexts_range(week_start, week_end), [])
    ingest_logs = _safe_read("bhavcopy_ingest_log", lambda: postgres.get_bhavcopy_ingest_logs_range(week_start, week_end), [])
    open_positions = _safe_read("open_positions", postgres.get_open_positions, [])
    trades = _safe_read("trades", postgres.get_all_trades, [])
    nav_history = _safe_read("nav_history", postgres.get_nav_history, [])
    prev_report = _safe_read("previous_weekly_report", lambda: postgres.get_previous_weekly_report(week_start), None)
    recent_lessons_rows = _safe_read("previous_lessons", lambda: postgres.get_lessons(limit=10), [])
    prev_lessons = [
        str(r.get("text", ""))
        for r in recent_lessons_rows
        if str(r.get("week_start", ""))[:10] < week_start
    ]

    near_miss_syms = sorted({
        str(g.get("symbol", "")).upper()
        for g in gate_results
        if 0 < len(g.get("failing_rules") or []) <= 2 and g.get("symbol")
    })
    future_bars_by_symbol: dict[str, list[dict[str, Any]]] = {}
    if near_miss_syms:
        raw_future = _safe_read(
            "bhavcopy_bars_future",
            lambda: postgres.get_bhavcopy_bars_after_date(near_miss_syms, week_start),
            [],
        )
        for row in raw_future:
            sym = str(row.get("symbol", "")).upper()
            future_bars_by_symbol.setdefault(sym, []).append(row)

    report, lessons, proposals = build_weekly_report(
        week_start=week_start,
        week_end=week_end,
        closed_positions=closed,
        open_positions=open_positions,
        trades=trades,
        nav_history=nav_history,
        gate_results=gate_results,
        gate_evaluations=gate_evaluations,
        run_funnel_rows=run_funnel_rows,
        research_reports=research_reports,
        watchlist_rows=watchlist_rows,
        pending_orders=pending_orders,
        alerts=alerts,
        daily_reports=daily_reports,
        run_context_rows=run_context_rows,
        ingest_logs=ingest_logs,
        future_bars_by_symbol=future_bars_by_symbol,
        prev_weekly_report=prev_report,
        prev_lessons=prev_lessons,
        profile=profile,
        overrides=overrides,
        settings=settings,
    )

    if settings.weekly_review_llm_narrative:
        report["narrative"] = maybe_generate_narrative(
            report,
            enabled=True,
            model=settings.weekly_review_narrative_model,
        )

    if args.dry_run:
        print(report["report_md"])
        print("\n--- REPORT JSON ---")
        print(json.dumps(report, indent=2, default=str))
        return 0

    try:
        postgres.put_weekly_report({
            **report,
            "performance": {
                **report["performance"],
                "eval_clock": report["eval_clock"],
                "scanner": report["scanner"],
                "engineering_actions": report["engineering_actions"],
                "verdict": report["verdict"],
            },
        })
    except Exception as exc:
        logger.warning("Failed to upsert weekly_reports row (non-fatal): %s", exc)

    for text in lessons:
        postgres.insert_lesson(
            week_start=week_start,
            text=text,
            supporting_stats=report["stats"],
            lesson_hash=_lesson_hash(week_start, text),
        )

    for prop in proposals:
        postgres.insert_rule_proposal(
            key=prop["key"],
            current_value=prop["current_value"],
            proposed_value=prop["proposed_value"],
            rationale=prop["rationale"],
            week_start=week_start,
            proposal_hash=_proposal_hash(week_start, prop),
            evidence=prop.get("evidence"),
        )

    top_findings = [
        f"[{f['severity']}] {f['id']}: {f['title']}"
        for f in (report.get("findings") or [])[:3]
    ]
    funnel_totals = (report.get("funnel") or {}).get("totals") or {}
    perf = report.get("performance") or {}
    clock = report.get("eval_clock") or {}
    send(AlertEvent(
        kind="WEEKLY_REVIEW",
        severity="INFO",
        run_date=run_date,
        payload={
            "verdict": report["verdict"],
            "closed_trades": report["stats"]["closed_trades"],
            "hit_rate_pct": report["stats"]["hit_rate_pct"],
            "pending_proposals": len(proposals),
            "funnel_line": (
                f"Scanned {funnel_totals.get('scanned', 0)} · "
                f"{funnel_totals.get('candidates', 0)} cands · "
                f"{funnel_totals.get('researched', 0)} researched · "
                f"{funnel_totals.get('pm_buy', 0)} BUY · "
                f"{funnel_totals.get('gate_passed', 0)} passed · "
                f"{funnel_totals.get('queued', 0)} queued · "
                f"{funnel_totals.get('filled', 0)} filled"
            ),
            "top_findings": top_findings,
            "week_return_pct": perf.get("week_return_pct", 0.0),
            "nifty_week_return_pct": perf.get("nifty_week_return_pct"),
            "eval_clock_label": (
                f"{clock.get('closed_trades', 0)}/{clock.get('target_trades', 50)} trades · "
                f"{clock.get('trading_days_elapsed', 0)}/{clock.get('target_days', 60)} days · "
                f"ETA {clock.get('projection_label', 'not estimable')}"
            ),
        },
    ))
    logger.info(
        "Weekly review complete: %s | %d lessons, %d proposals.",
        report["verdict"], len(lessons), len(proposals),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
