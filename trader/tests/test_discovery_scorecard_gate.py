"""
Phase 2 tests: WS4 (Discovery & Calendar), WS5 (Scorecard), WS6 (14-rule Autopilot Gate).
"""
from __future__ import annotations

import pytest

from trader.agents.models import ScorecardDimension, ScorecardOutput
from trader.autopilot.gate import evaluate_autopilot_gate, rank_and_select_candidates
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.discovery.calendar import EventCheckResult, check_corporate_events, is_nse_holiday
from trader.discovery.scanner import scan_candidates
from trader.discovery.universe import get_ticker_meta
from trader.levels.calculator import LevelsResult


def _good_levels() -> LevelsResult:
    return LevelsResult(
        entry_low=990.0,
        entry_high=1000.0,
        stop_loss=950.0,
        stop_distance_pct=5.0,
        target1=1120.0,
        target2=1180.0,
        gross_rr=2.4,
        net_rr=2.25,
        qty=50,
        position_value_inr=50_000.0,
        sizing_note="risk_rule",
    )


def _good_gate_kwargs() -> dict:
    return dict(
        symbol="TCS",
        sector="IT",
        run_date="2026-06-02",
        rules=get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5)),
        levels=_good_levels(),
        scorecard_total=4.1,
        pm_samples=["BUY", "BUY", "BUY"],
        news_output={"sentiment_label": "BULLISH"},
        technical_output={"technical_signal": "BUY"},
        fundamentals_output={"fundamental_bias": "BULLISH"},
        bull_bear_output={"debate_winner": "BULL"},
        nav_inr=1_000_000.0,
        cash_inr=800_000.0,
        open_positions_count=1,
        circuit_breaker_buy_blocked=False,
        is_restricted=False,
        avg_traded_value_cr=25.0,
        event_check=EventCheckResult(calendar_readable=True, has_upcoming_event=False),
        data_is_fresh=True,
        is_circuit_locked=False,
        new_entries_today=0,
        sectors_entered_today=set(),
        recently_stopped_out=False,
        weekly_return_pct=0.5,
        daily_llm_cost_usd=0.10,
    )


# ── WS4: Discovery & Calendar ────────────────────────────────────────────────

class TestDiscoveryAndCalendar:
    def test_get_ticker_meta_any_nse_symbol(self):
        tcs = get_ticker_meta("TCS")
        assert tcs.sector == "IT"
        unknown = get_ticker_meta("NEWIPO.NS")
        assert unknown.symbol == "NEWIPO"
        assert unknown.sector == "Unknown"

    def test_nse_holiday_calendar(self):
        assert is_nse_holiday("2026-01-26") is True   # Republic Day
        assert is_nse_holiday("2026-06-06") is True   # Saturday
        assert is_nse_holiday("2026-06-02") is False  # Tuesday

    def test_corporate_event_blocks_inside_window(self):
        cal = {"TCS": [{"type": "Results", "date": "2026-06-05"}]}
        res = check_corporate_events("TCS", "2026-06-02", window_trading_days=5, calendar_source=cal)
        assert res.calendar_readable is True
        assert res.has_upcoming_event is True

    def test_scanner_limits_to_8_and_flags_already_ran(self):
        bars = []
        for i in range(21):
            close = 100.0 if i < 20 else 130.0
            vol = 100_000 if i < 20 else 300_000
            bars.append({"open": close - 1, "high": close + 1, "low": close - 2, "close": close, "volume": vol})
        cands = scan_candidates(market_bars={"DIXON": bars}, max_candidates=8)
        assert len(cands) == 1
        assert cands[0].symbol == "DIXON"
        assert cands[0].already_ran is True


# ── WS5: Scorecard ───────────────────────────────────────────────────────────

class TestScorecard:
    def test_weighted_total_and_labels(self):
        sc = ScorecardOutput(
            ticker="TCS",
            business_quality=ScorecardDimension(score=5, reason="Strong"),
            growth=ScorecardDimension(score=4, reason="Steady"),
            balance_sheet=ScorecardDimension(score=5, reason="Debt free"),
            valuation=ScorecardDimension(score=3, reason="Fair"),
            technical_setup=ScorecardDimension(score=4, reason="Breakout"),
            catalyst_context=ScorecardDimension(score=4, reason="Order win"),
        )
        # 5*.2 + 4*.2 + 5*.15 + 3*.2 + 4*.15 + 4*.1 = 1.0 + 0.8 + 0.75 + 0.6 + 0.6 + 0.4 = 4.15
        assert sc.weighted_total == 4.15
        assert sc.label == "Strong interest"


# ── WS6: Autopilot Gate (G1..G14) ────────────────────────────────────────────

class TestAutopilotGate:
    def test_all_rules_pass(self):
        res = evaluate_autopilot_gate(**_good_gate_kwargs())
        assert res.outcome == "QUEUED"
        assert res.failing_rules == []
        assert len(res.rules) == 14

    def test_g1_autopilot_disabled(self):
        kw = _good_gate_kwargs()
        kw["rules"] = get_effective_rules(InvestorProfile(autopilot_enabled=False))
        res = evaluate_autopilot_gate(**kw)
        assert "G1" in res.failing_rules

    def test_g2_circuit_breaker(self):
        kw = _good_gate_kwargs()
        kw["circuit_breaker_buy_blocked"] = True
        res = evaluate_autopilot_gate(**kw)
        assert "G2" in res.failing_rules

    def test_g3_restricted_or_illiquid(self):
        kw = _good_gate_kwargs()
        kw["avg_traded_value_cr"] = 2.0
        res = evaluate_autopilot_gate(**kw)
        assert "G3" in res.failing_rules

    def test_g4_zero_qty_or_oversized(self):
        kw = _good_gate_kwargs()
        bad_lv = _good_levels()
        bad_lv.qty = 0
        kw["levels"] = bad_lv
        res = evaluate_autopilot_gate(**kw)
        assert "G4" in res.failing_rules

    def test_g5_no_slots_or_low_cash(self):
        kw = _good_gate_kwargs()
        kw["open_positions_count"] = 5
        res = evaluate_autopilot_gate(**kw)
        assert "G5" in res.failing_rules

    def test_g6_low_rr(self):
        kw = _good_gate_kwargs()
        bad_lv = _good_levels()
        bad_lv.net_rr = 1.5
        kw["levels"] = bad_lv
        res = evaluate_autopilot_gate(**kw)
        assert "G6" in res.failing_rules

    def test_g7_stop_too_wide_for_horizon(self):
        kw = _good_gate_kwargs()
        bad_lv = _good_levels()
        bad_lv.stop_distance_pct = 12.0  # > 8% swing limit
        kw["levels"] = bad_lv
        res = evaluate_autopilot_gate(**kw)
        assert "G7" in res.failing_rules

    def test_g8_low_scorecard(self):
        kw = _good_gate_kwargs()
        kw["scorecard_total"] = 3.1
        res = evaluate_autopilot_gate(**kw)
        assert "G8" in res.failing_rules

    def test_g9_agent_disagreement(self):
        kw = _good_gate_kwargs()
        kw["pm_samples"] = ["BUY", "HOLD", "BUY"]
        res = evaluate_autopilot_gate(**kw)
        assert "G9" in res.failing_rules

    def test_g10_unreadable_calendar_fails_closed(self):
        kw = _good_gate_kwargs()
        kw["event_check"] = EventCheckResult(calendar_readable=False, has_upcoming_event=False)
        res = evaluate_autopilot_gate(**kw)
        assert "G10" in res.failing_rules

    def test_g11_stale_or_circuit_locked(self):
        kw = _good_gate_kwargs()
        kw["data_is_fresh"] = False
        res = evaluate_autopilot_gate(**kw)
        assert "G11" in res.failing_rules

    def test_g12_sector_or_daily_limit_or_stopout_cooldown(self):
        kw = _good_gate_kwargs()
        kw["sectors_entered_today"] = {"IT"}
        res = evaluate_autopilot_gate(**kw)
        assert "G12" in res.failing_rules

    def test_g13_weekly_loss_brake(self):
        kw = _good_gate_kwargs()
        kw["weekly_return_pct"] = -3.5
        res = evaluate_autopilot_gate(**kw)
        assert "G13" in res.failing_rules

    def test_g14_llm_budget_exhausted(self):
        kw = _good_gate_kwargs()
        kw["daily_llm_cost_usd"] = 1.50
        res = evaluate_autopilot_gate(**kw)
        assert "G14" in res.failing_rules

    def test_multiple_rules_fail_at_once(self):
        kw = _good_gate_kwargs()
        kw["scorecard_total"] = 2.5
        kw["is_restricted"] = True
        kw["weekly_return_pct"] = -4.0
        res = evaluate_autopilot_gate(**kw)
        assert res.outcome == "SKIPPED"
        assert set(res.failing_rules) >= {"G3", "G8", "G13"}

    def test_ranking_and_slot_overflow(self):
        cands = [
            {"symbol": "A", "sector": "IT", "score": 4.2, "net_rr": 2.5},
            {"symbol": "B", "sector": "IT", "score": 4.0, "net_rr": 3.0},      # same sector -> skipped
            {"symbol": "C", "sector": "Banking", "score": 3.8, "net_rr": 2.2},
            {"symbol": "D", "sector": "Pharma", "score": 3.6, "net_rr": 2.1},  # exceeds daily cap 2
        ]
        selected, overflow = rank_and_select_candidates(cands, free_slots=3, remaining_daily_entries=2)
        assert [s["symbol"] for s in selected] == ["A", "C"]
        assert [o["symbol"] for o in overflow] == ["B", "D"]
