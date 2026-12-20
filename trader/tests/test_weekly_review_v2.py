"""
Comprehensive offline tests for Weekly Review v2 diagnostic modules, findings engine,
near-miss replay, sensitivity monotonicity, idempotency, Slack limits, and mock dry-run.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from trader import weekly_review
from trader.alerts.slack import AlertEvent, build_message, send
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import Settings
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
from trader.review.near_misses import analyze_near_misses, replay_candidate
from trader.review.portfolio import analyze_evaluation_clock, analyze_performance
from trader.review.regime import analyze_regime
from trader.review.scanner_health import analyze_data_health, analyze_scanner_quality
from trader.review.sensitivity import analyze_sensitivity


def _empty_sections() -> dict:
    return {
        "funnel": analyze_funnel(),
        "blockers": analyze_blockers(),
        "sensitivity": analyze_sensitivity(),
        "near_misses": analyze_near_misses(),
        "agents": analyze_agents(),
        "data_health": analyze_data_health(week_start="2026-12-14", week_end="2026-12-18", expected_days=[]),
        "regime": analyze_regime(),
        "performance": analyze_performance(week_start="2026-12-14", week_end="2026-12-18"),
        "eval_clock": analyze_evaluation_clock(as_of_date="2026-12-19"),
        "config_diff": diff_configs({"a": 1}, None),
    }


class TestEmptyInputs:
    def test_all_modules_handle_empty_inputs(self):
        s = _empty_sections()
        assert s["funnel"]["source"] == "empty"
        assert s["blockers"]["total_evaluations"] == 0
        assert s["sensitivity"]["total_evaluations"] == 0
        assert s["near_misses"]["total_near_misses"] == 0
        assert s["agents"]["candidates_researched"] == 0
        assert analyze_scanner_quality()["total_candidates"] == 0
        assert s["regime"]["label"] == "INSUFFICIENT_DATA"
        assert s["performance"]["zero_trades"] is True
        assert s["eval_clock"]["projection_label"] == "not estimable"
        findings, eng = generate_findings(**s)
        assert any(f["id"] == "ZERO_ACTIVITY" for f in findings)
        assert isinstance(eng, list)


class TestZeroActivityCauseChains:
    @pytest.mark.parametrize(
        "label,funnel_row,gate_rows,pending_rows,expected_cause",
        [
            (
                "no_candidates",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 0, "researched": 0, "pm_buy": 0, "gate_evaluated": 0, "gate_passed": 0, "queued": 0},
                [],
                [],
                "no_candidates",
            ),
            (
                "research_failures",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 5, "researched": 0, "research_failed": 5, "pm_buy": 0, "gate_evaluated": 0, "gate_passed": 0, "queued": 0},
                [],
                [],
                "research_failures",
            ),
            (
                "no_buy_proposals",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 5, "researched": 5, "research_failed": 0, "pm_buy": 0, "gate_evaluated": 5, "gate_passed": 0, "queued": 0},
                [],
                [],
                "no_buy_proposals",
            ),
            (
                "blocked_data",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 4, "researched": 4, "pm_buy": 4, "gate_evaluated": 4, "gate_passed": 0, "queued": 0},
                [
                    {"date": "2026-12-14", "symbol": f"SYM{i}", "failing_rules": ["G3"], "rule_causes": {"G3": "data"}, "rules": [{"id": "G3", "passed": False, "detail": "ASM/GSM list unreachable"}]}
                    for i in range(4)
                ],
                [],
                "all_blocked_at_gate",
            ),
            (
                "blocked_strategy",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 4, "researched": 4, "pm_buy": 4, "gate_evaluated": 4, "gate_passed": 0, "queued": 0},
                [
                    {"date": "2026-12-14", "symbol": f"SYM{i}", "failing_rules": ["G6"], "rule_causes": {"G6": "strategy"}, "rules": [{"id": "G6", "passed": False, "detail": "Net R:R 1.40 < 2.00"}]}
                    for i in range(4)
                ],
                [],
                "all_blocked_at_gate",
            ),
            (
                "queued_expired",
                {"run_date": "2026-12-14", "universe_symbols_with_bars": 498, "scan_candidates": 2, "researched": 2, "pm_buy": 2, "gate_evaluated": 2, "gate_passed": 2, "queued": 2, "orders_filled": 0, "orders_expired": 2},
                [],
                [{"status": "EXPIRED"}, {"status": "EXPIRED"}],
                "queued_all_expired",
            ),
        ],
    )
    def test_cause_chain_identifies_primary_cause(self, label, funnel_row, gate_rows, pending_rows, expected_cause):
        s = _empty_sections()
        s["funnel"] = analyze_funnel(run_funnel_rows=[funnel_row], gate_results=gate_rows, pending_orders=pending_rows)
        s["blockers"] = analyze_blockers(gate_rows)
        findings, eng = generate_findings(**s, pending_orders=pending_rows)
        zero = next(f for f in findings if f["id"] == "ZERO_ACTIVITY")
        assert zero["primary_cause"] == expected_cause, f"{label}: got {zero['primary_cause']}"
        if label == "blocked_data":
            assert any(f["id"] == "DATA_BLOCKED" for f in findings)
            assert any(a["id"] == "FIX_DATA_BLOCKED" for a in eng)
            assert "data-caused" in zero["evidence"]
        if label == "blocked_strategy":
            assert not any(f["id"] == "DATA_BLOCKED" for f in findings)
            assert "strategy-caused" in zero["evidence"]


class TestNearMissReplay:
    def test_stop_wins_same_bar_tie(self):
        res = replay_candidate(
            symbol="TCS",
            decision_date="2026-12-10",
            levels={"entry_low": 98, "entry_high": 100, "stop": 95, "target1": 110, "horizon_days": 5},
            future_bars=[
                {"date": "2026-12-11", "open": 100, "high": 112, "low": 94, "close": 108},
            ],
        )
        assert res["status"] == "CLOSED"
        assert res["exit_reason"] == "STOP_HIT"
        assert res["exit_price"] == 95.0
        assert res["r_multiple"] < 0

    def test_target_hit(self):
        res = replay_candidate(
            symbol="INFY",
            decision_date="2026-12-10",
            levels={"entry_low": 98, "entry_high": 100, "stop": 95, "target1": 110, "horizon_days": 5},
            future_bars=[
                {"date": "2026-12-11", "open": 100, "high": 103, "low": 99, "close": 102},
                {"date": "2026-12-12", "open": 103, "high": 111, "low": 102, "close": 109},
            ],
        )
        assert res["status"] == "CLOSED"
        assert res["exit_reason"] == "TARGET_HIT"
        assert res["exit_price"] == 110.0
        assert res["won"] is True

    def test_gap_above_zone_cancels(self):
        res = replay_candidate(
            symbol="LT",
            decision_date="2026-12-10",
            levels={"entry_low": 98, "entry_high": 100, "stop": 95, "target1": 110, "horizon_days": 5},
            future_bars=[
                {"date": "2026-12-11", "open": 103, "high": 112, "low": 102, "close": 110},
            ],
        )
        assert res["status"] == "EXPIRED_GAP_ABOVE"

    def test_time_exit(self):
        res = replay_candidate(
            symbol="ITC",
            decision_date="2026-12-10",
            levels={"entry_low": 98, "entry_high": 100, "stop": 90, "target1": 120, "horizon_days": 3},
            future_bars=[
                {"date": "2026-12-11", "open": 100, "high": 104, "low": 98, "close": 102},
                {"date": "2026-12-12", "open": 102, "high": 105, "low": 101, "close": 104},
                {"date": "2026-12-13", "open": 104, "high": 106, "low": 102, "close": 105},
                {"date": "2026-12-14", "open": 105, "high": 130, "low": 105, "close": 128},  # past horizon
            ],
        )
        assert res["status"] == "CLOSED"
        assert res["exit_reason"] == "TIME_EXIT"
        assert res["exit_price"] == 105.0

    def test_no_lookahead_ignores_decision_day_and_earlier(self):
        res = replay_candidate(
            symbol="RELIANCE",
            decision_date="2026-12-10",
            levels={"entry_low": 98, "entry_high": 100, "stop": 95, "target1": 110, "horizon_days": 3},
            future_bars=[
                {"date": "2026-12-09", "open": 100, "high": 150, "low": 50, "close": 100},
                {"date": "2026-12-10", "open": 100, "high": 150, "low": 50, "close": 100},
            ],
        )
        assert res["status"] == "NO_DATA"

    def test_small_cohort_marked_too_few_to_act(self):
        nm = analyze_near_misses(
            [{"date": "2026-12-10", "symbol": "TCS", "failing_rules": ["G6"], "levels": {"entry_low": 98, "entry_high": 100, "stop": 95, "target1": 110}}],
            future_bars_by_symbol={"TCS": [{"date": "2026-12-11", "open": 100, "high": 111, "low": 99, "close": 109}]},
        )
        assert nm["label"] == "counterfactual, not real P&L"
        assert nm["cohorts"][0]["too_few_to_act"] is True
        assert nm["cohorts"][0]["note"] == "too few to act on"


class TestSensitivityMonotonicity:
    def test_loosening_threshold_never_reduces_passes(self):
        gate_rows = [
            {
                "date": "2026-12-14",
                "symbol": f"S{i}",
                "failing_rules": ["G6"] if rr < 2.0 else [],
                "structured_rules": [
                    {"id": "G6", "value": rr, "threshold": 2.0, "passed": rr >= 2.0, "cause": "strategy"},
                    {"id": "G8", "value": sc, "threshold": 3.5, "passed": sc >= 3.5, "cause": "strategy"},
                    {"id": "G7", "value": stp, "threshold": 8.0, "passed": stp <= 8.0, "cause": "strategy"},
                    {"id": "G3", "value": liq, "threshold": 5.0, "passed": liq >= 5.0, "cause": "strategy"},
                ],
            }
            for i, (rr, sc, stp, liq) in enumerate([
                (1.2, 3.1, 4.0, 2.0),
                (1.6, 3.4, 6.0, 4.0),
                (1.9, 3.6, 8.5, 6.0),
                (2.1, 3.9, 10.0, 9.0),
                (2.4, 4.2, 5.0, 12.0),
            ])
        ]
        sens = analyze_sensitivity(gate_rows, min_rr=2.0, min_score=3.5, max_stop_pct=8.0, min_avg_traded_value_cr=5.0)
        for rid, direction in [("G6", "ge"), ("G8", "ge"), ("G3", "ge")]:
            steps = sens["rules"][rid]["steps"]
            # Higher threshold => fewer or equal passes
            for a, b in zip(steps, steps[1:]):
                assert b["pass_rule"] <= a["pass_rule"]
                assert b["pass_all"] <= a["pass_all"]
        # For stop distance (<= limit), higher limit => more or equal passes
        g7_steps = sens["rules"]["G7"]["steps"]
        for a, b in zip(g7_steps, g7_steps[1:]):
            assert b["pass_rule"] >= a["pass_rule"]
            assert b["pass_all"] >= a["pass_all"]


class TestConfigDiffAndEvalClock:
    def test_config_diff_detects_change(self):
        s = Settings()
        r1 = get_effective_rules(InvestorProfile(horizon="swing"), settings=s)
        r2 = get_effective_rules(InvestorProfile(horizon="swing"), overrides={"MIN_RR": "1.75"}, settings=s)
        c1 = build_config_snapshot(r1, s, git_sha="abc123")
        c2 = build_config_snapshot(r2, s, overrides={"MIN_RR": "1.75"}, git_sha="abc123")
        d = diff_configs(c2, c1)
        assert d["changed"] is True
        assert any(ch["key"] == "min_rr" for ch in d["changes"])

    def test_eval_clock_zero_vs_positive_pace(self):
        zero = analyze_evaluation_clock(closed_positions=[], nav_history=[{"date": "2026-12-14"}], as_of_date="2026-12-19")
        assert zero["projected_date"] is None
        assert zero["projection_label"] == "not estimable"

        closed = [{"exit_date": "2026-12-15"} for _ in range(8)]
        pos = analyze_evaluation_clock(closed_positions=closed, nav_history=[{"date": "2026-12-15"}], as_of_date="2026-12-19")
        assert pos["trades_per_week"] == 2.0
        assert pos["projected_weeks_to_50"] == 21.0
        assert pos["projected_date"] is not None


class TestProposalsAndLessons:
    def test_all_four_whitelisted_keys_and_guards(self):
        empty = compute_review_stats([])
        assert generate_rule_proposals(empty) == []

        # Data-dominated G10 cohort must NEVER produce a proposal
        nm_data = {"cohorts": [{"rule_id": "G10", "sample_size": 35, "avg_r": 0.8, "hit_rate_pct": 65.0}]}
        bl_data = {"rules": [{"rule_id": "G10", "primary_cause": "data"}]}
        assert generate_rule_proposals(empty, near_misses=nm_data, blockers=bl_data) == []

        # Strategy-caused near-miss cohorts >= 30 can emit proposals for all 4 keys
        nm_strat = {
            "cohorts": [
                {"rule_id": "G6", "sample_size": 35, "avg_r": 0.6, "hit_rate_pct": 60.0},
                {"rule_id": "G8", "sample_size": 32, "avg_r": 0.5, "hit_rate_pct": 58.0},
                {"rule_id": "G10", "sample_size": 30, "avg_r": 0.45, "hit_rate_pct": 55.0},
                {"rule_id": "G7", "sample_size": 31, "avg_r": 0.55, "hit_rate_pct": 57.0},
            ]
        }
        props = generate_rule_proposals(empty, near_misses=nm_strat)
        keys = {p["key"] for p in props}
        assert keys == {"MIN_RR", "MIN_SCORE", "EVENT_WINDOW_DAYS", "STOP_METHOD"}
        for p in props:
            assert "resets the frozen-config evaluation clock" in p["rationale"]
            assert p["evidence"]["basis"] == "near_miss"

    def test_lessons_deduplicated_against_previous_week(self):
        stats = compute_review_stats([])
        findings = [{"title": "Zero trades", "evidence": "0 fills"}, {"title": "New finding", "evidence": "G6"}]
        lessons = generate_structured_lessons(stats, findings=findings, prev_lessons=["Zero trades: 0 fills"])
        assert len(lessons) == 1
        assert "New finding" in lessons[0]


class TestIdempotencyAndSlack:
    def test_rerun_same_week_is_idempotent_and_dedupes_slack(self, monkeypatch):
        monkeypatch.setenv("PAPER_TRADING_MODE", "true")
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/X")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        reports_store = {}
        lessons_store = {}
        props_store = {}
        alerts_seen = set()
        slack_posts = []

        def fake_put_report(r):
            reports_store[r["week_start"]] = r

        def fake_insert_lesson(week_start, text, supporting_stats, lesson_hash=None):
            lessons_store[(week_start, lesson_hash)] = text

        def fake_insert_prop(key, current_value, proposed_value, rationale, week_start=None, proposal_hash=None, evidence=None):
            props_store[(week_start, proposal_hash)] = key

        def fake_insert_alert(**kw):
            dk = kw["dedupe_key"]
            if dk in alerts_seen:
                return False
            alerts_seen.add(dk)
            return True

        from contextlib import ExitStack

        patches = [
            patch("trader.weekly_review.postgres.advisory_lock", side_effect=lambda *_a, **_kw: __import__("contextlib").nullcontext(True)),
            patch("trader.weekly_review.postgres.get_closed_positions", return_value=[]),
            patch("trader.weekly_review.postgres.get_profile", return_value=None),
            patch("trader.weekly_review.postgres.get_rule_overrides", return_value={}),
            patch("trader.weekly_review.postgres.get_gate_results_since", return_value=[]),
            patch("trader.weekly_review.postgres.get_gate_evaluations_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_run_funnel_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_research_reports_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_watchlist_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_pending_orders_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_alerts_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_daily_reports_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_run_contexts_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_bhavcopy_ingest_logs_range", return_value=[]),
            patch("trader.weekly_review.postgres.get_open_positions", return_value=[]),
            patch("trader.weekly_review.postgres.get_all_trades", return_value=[]),
            patch("trader.weekly_review.postgres.get_nav_history", return_value=[]),
            patch("trader.weekly_review.postgres.get_previous_weekly_report", return_value=None),
            patch("trader.weekly_review.postgres.get_lessons", return_value=[]),
            patch("trader.weekly_review.postgres.put_weekly_report", side_effect=fake_put_report),
            patch("trader.weekly_review.postgres.insert_lesson", side_effect=fake_insert_lesson),
            patch("trader.weekly_review.postgres.insert_rule_proposal", side_effect=fake_insert_prop),
            patch("trader.alerts.slack.postgres.insert_alert", side_effect=fake_insert_alert),
            patch("trader.alerts.slack.postgres.update_alert_delivery"),
            patch("trader.alerts.slack._post_with_retries", side_effect=lambda u, p: slack_posts.append(p)),
        ]
        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            assert weekly_review.main(["--week-ending", "2026-12-19"]) == 0
            snap_reports = len(reports_store)
            snap_lessons = dict(lessons_store)
            snap_props = dict(props_store)
            assert weekly_review.main(["--week-ending", "2026-12-19"]) == 0

        assert len(reports_store) == snap_reports == 1
        assert lessons_store == snap_lessons
        assert props_store == snap_props
        assert len(slack_posts) == 1
        get_settings.cache_clear()

    def test_slack_payload_limits_and_weekend_send(self, monkeypatch):
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/X")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        ev = AlertEvent(
            kind="WEEKLY_REVIEW",
            severity="INFO",
            run_date="2026-12-19",  # Saturday
            payload={
                "verdict": "0 trades · biggest drop: gate_passed · top blocker G6, strategy-caused",
                "funnel_line": "Scanned 498 · 8 cands · 8 researched · 3 BUY · 0 passed · 0 queued · 0 filled",
                "top_findings": ["x" * 500, "y" * 500, "z" * 500],
                "week_return_pct": 0.0,
                "nifty_week_return_pct": 1.25,
                "eval_clock_label": "0/50 trades · 5/60 days · ETA not estimable",
            },
        )
        msg = build_message(ev, dashboard_base_url="https://quants.example.com")
        assert len(msg["blocks"][0]["text"]["text"]) <= 150
        assert len(msg["blocks"][1]["text"]["text"]) <= 2900

        sent = []
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            assert send(ev, is_holiday_fn=lambda _d: True, post_fn=lambda u, p: sent.append(p)) is True
        assert len(sent) == 1
        get_settings.cache_clear()

    def test_digest_post_close_includes_funnel_line(self):
        ev = AlertEvent(
            kind="DIGEST_POST_CLOSE",
            severity="INFO",
            run_date="2026-12-18",
            payload={
                "nav_inr": 1_000_000,
                "daily_return_pct": 0.0,
                "cumulative_return_pct": 0.0,
                "drawdown_pct": 0.0,
                "open_positions": 0,
                "near_stop": "none",
                "funnel_line": "Scanned 497 · 8 candidates · 8 researched · 3 BUY proposals · 0 passed gate (top blocker G6) · 0 queued",
            },
        )
        msg = build_message(ev)
        assert "Scanned 497" in msg["text"]
        assert "top blocker G6" in msg["text"]


class TestMockDryRunCli:
    def test_mock_dry_run_outputs_full_report_without_db_or_slack(self, monkeypatch, capsys):
        monkeypatch.setenv("PAPER_TRADING_MODE", "true")
        monkeypatch.setenv("IS_MOCK", "true")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        with patch("trader.weekly_review.postgres._get_connection", side_effect=AssertionError("DB must not be touched")), \
             patch("trader.weekly_review.send", side_effect=AssertionError("Slack must not be called")):
            rc = weekly_review.main(["--dry-run", "--week-ending", "2026-12-19"])

        assert rc == 0
        out = capsys.readouterr().out
        assert "Weekly Diagnostic Review" in out
        assert "0 trades" in out
        assert "--- REPORT JSON ---" in out
        payload = json.loads(out.split("--- REPORT JSON ---\n", 1)[1])
        assert payload["version"] == "2.0"
        assert payload["blockers"]["top_blocker"]["rule_id"] == "G6"
        assert payload["near_misses"]["label"] == "counterfactual, not real P&L"
        get_settings.cache_clear()
