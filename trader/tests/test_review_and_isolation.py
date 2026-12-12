"""
Phase 4 tests: WS8 (Weekly Review & Whitelisted Proposals) and INSTANCE_ID isolation.
"""
from __future__ import annotations

from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import Settings
from trader.review.analyzer import (
    compute_review_stats,
    generate_rule_proposals,
    generate_structured_lessons,
)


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

    def test_proposals_only_when_sample_ge_20_and_whitelisted(self):
        few = compute_review_stats([{"realised_pnl_inr": -100, "r_multiple": -1.0}] * 10)
        assert generate_rule_proposals(few) == []

        many_losses = compute_review_stats(
            [{"realised_pnl_inr": -1000, "r_multiple": -1.0, "exit_reason": "STOP_HIT"}] * 25
        )
        props = generate_rule_proposals(many_losses, current_min_rr=2.0, current_min_score=3.5)
        assert len(props) == 2
        keys = {p["key"] for p in props}
        assert keys == {"MIN_SCORE", "MIN_RR"}


class TestInstanceIdIsolation:
    def test_rules_carry_separate_instance_ids(self):
        s_main = Settings(instance_id="main")
        s_base = Settings(instance_id="rules_baseline")
        r_main = get_effective_rules(InvestorProfile(instance_id="main", risk_pct=0.01), settings=s_main)
        r_base = get_effective_rules(InvestorProfile(instance_id="rules_baseline", risk_pct=0.02), settings=s_base)
        assert r_main.instance_id == "main"
        assert r_base.instance_id == "rules_baseline"
        assert r_main.risk_pct != r_base.risk_pct
