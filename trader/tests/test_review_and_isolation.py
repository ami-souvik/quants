"""
Phase 4 tests: WS8 (Weekly Review & Whitelisted Proposals) and INSTANCE_ID isolation.
"""
from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import patch

from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import Settings
from trader.review.analyzer import (
    compute_review_stats,
    generate_rule_proposals,
    generate_structured_lessons,
)
from trader import weekly_review


class TestWeeklyReview:
    def test_review_stats_and_lessons(self):
        closed = [
            {"realised_pnl_inr": 5000.0, "r_multiple": 2.0, "exit_reason": "TARGET_HIT"},
            {"realised_pnl_inr": -2500.0, "r_multiple": -1.0, "exit_reason": "STOP_HIT"},
            {"realised_pnl_inr": 3000.0, "r_multiple": 1.2, "exit_reason": "TARGET_HIT"},
            {"realised_pnl_inr": 500.0, "r_multiple": 0.2, "exit_reason": "TIME_EXIT"},
        ]
        gates = [{"failing_rules": ["G6"]}, {"failing_rules": ["G6", "G8"]}]
        stats = compute_review_stats(closed, gate_results=gates)

        assert stats.closed_trades == 4
        assert stats.wins == 3
        assert stats.hit_rate_pct == 75.0
        assert stats.avg_r == 0.6
        assert stats.rule_block_counts == {"G6": 2, "G8": 1}

        lessons = generate_structured_lessons(stats)
        assert 1 <= len(lessons) <= 5
        assert "4/50" in lessons[0]
        assert any("G6" in l for l in lessons)

    def test_zero_closed_trades_still_reports_top_gate_blocker(self):
        stats = compute_review_stats([], gate_results=[{"failing_rules": ["G6", "G9"]}, {"failing_rules": ["G6"]}])
        lessons = generate_structured_lessons(stats)
        assert len(lessons) == 2
        assert "No closed trades yet" in lessons[0]
        assert "Most frequent gate blocker: G6 (2 candidates skipped)." in lessons[1]

    def test_weekly_review_main_wires_gate_results(self, monkeypatch):
        monkeypatch.setenv("PAPER_TRADING_MODE", "true")
        recorded_lessons = []
        with patch("trader.weekly_review.postgres.advisory_lock", return_value=nullcontext(True)), \
             patch("trader.weekly_review.postgres.get_closed_positions", return_value=[]), \
             patch("trader.weekly_review.postgres.get_profile", return_value=None), \
             patch("trader.weekly_review.postgres.get_rule_overrides", return_value={}), \
             patch(
                 "trader.weekly_review.postgres.get_gate_results_since",
                 return_value=[{"failing_rules": ["G6"]}, {"failing_rules": ["G6", "G10"]}],
             ) as mock_gates, \
             patch("trader.weekly_review._safe_read", side_effect=lambda label, fn, default: fn() if label == "gate_results" else default), \
             patch("trader.weekly_review.postgres.put_weekly_report"), \
             patch(
                 "trader.weekly_review.postgres.insert_lesson",
                 side_effect=lambda **kw: recorded_lessons.append(kw),
             ), \
             patch("trader.weekly_review.postgres.insert_rule_proposal"), \
             patch("trader.weekly_review.send"):
            rc = weekly_review.main()

        assert rc == 0
        mock_gates.assert_called_once()
        assert any("G6" in item["text"] for item in recorded_lessons)
        assert recorded_lessons[0]["supporting_stats"]["rule_block_counts"] == {"G6": 2, "G10": 1}

    def test_proposals_only_when_sample_ge_20_and_whitelisted(self):
        few = compute_review_stats([{"realised_pnl_inr": -100, "r_multiple": -1.0}] * 10)
        assert generate_rule_proposals(few) == []

        many_losses = compute_review_stats(
            [{"realised_pnl_inr": -1000, "r_multiple": -1.0, "exit_reason": "STOP_HIT"}] * 25
        )
        props = generate_rule_proposals(many_losses, current_min_rr=2.0, current_min_score=3.5)
        assert len(props) == 3
        keys = {p["key"] for p in props}
        assert keys == {"MIN_SCORE", "MIN_RR", "STOP_METHOD"}


class TestInstanceIdIsolation:
    def test_rules_carry_separate_instance_ids(self):
        s_main = Settings(instance_id="main")
        s_base = Settings(instance_id="rules_baseline")
        r_main = get_effective_rules(InvestorProfile(instance_id="main", risk_pct=0.01), settings=s_main)
        r_base = get_effective_rules(InvestorProfile(instance_id="rules_baseline", risk_pct=0.02), settings=s_base)
        assert r_main.instance_id == "main"
        assert r_base.instance_id == "rules_baseline"
        assert r_main.risk_pct != r_base.risk_pct
