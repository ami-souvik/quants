"""
Phase 1 tests: WS1 (Paper Engine & Exits), WS2 (Profile & Effective Rules),
WS3 (Deterministic Levels & Sizing), plus a hand-checked replay test.
"""
from __future__ import annotations

import math
import pytest

from trader.agents.models import PMDecision
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.ledger.cost_model import TradeType, calculate_trade_cost, slippage_amount
from trader.ledger.exits import compute_r_multiple, evaluate_exit_bars, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.levels.calculator import compute_atr, compute_levels_and_size


# ── WS1: Open Fills & Gap Rules ──────────────────────────────────────────────

class TestPendingOrderOpenFills:
    def test_fills_at_next_open_plus_slippage_and_costs(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        order = {
            "symbol": "TCS",
            "qty": 10,
            "entry_low": 3800.0,
            "entry_high": 3850.0,
            "stop": 3700.0,
            "target1": 4150.0,
            "horizon_days": 10,
            "sector": "IT",
        }
        open_price = 3820.0
        fill, reason = ledger.fill_pending_order(order, open_price=open_price, trade_date="2026-06-02")

        assert reason is None
        assert fill is not None
        expected_fill_price = round(open_price * (1 + 3 / 10_000), 2)
        assert fill.fill_price == expected_fill_price

        tv = fill.fill_price * 10
        reg_cost = float(calculate_trade_cost(tv, TradeType.DELIVERY, "BUY").total)
        slip = float(slippage_amount(open_price * 10, bps=3))
        assert fill.regulatory_cost_inr == pytest.approx(round(reg_cost, 2), abs=0.05)
        assert fill.slippage_inr == pytest.approx(round(slip, 2), abs=0.05)
        assert fill.total_cost_inr == pytest.approx(round(reg_cost, 2), abs=0.05)

        expected_cash = round(1_000_000.0 - (fill.trade_value_inr + fill.regulatory_cost_inr), 2)
        assert ledger.cash_inr == expected_cash
        assert ledger.positions["TCS"].qty == 10
        assert ledger.positions["TCS"].status == "OPEN"

    def test_order_expires_on_up_gap_over_1_5_pct(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        order = {
            "symbol": "TCS",
            "qty": 10,
            "entry_low": 3800.0,
            "entry_high": 3850.0,
            "stop": 3700.0,
            "target1": 4150.0,
        }
        # 1.6% above 3850 = 3911.6
        fill, reason = ledger.fill_pending_order(order, open_price=3912.0, trade_date="2026-06-02")
        assert fill is None
        assert reason == "EXPIRED · gap above zone"
        assert ledger.cash_inr == 1_000_000.0
        assert "TCS" not in ledger.positions

    def test_order_expires_when_opened_below_stop(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        order = {
            "symbol": "TCS",
            "qty": 10,
            "entry_low": 3800.0,
            "entry_high": 3850.0,
            "stop": 3700.0,
            "target1": 4150.0,
        }
        fill, reason = ledger.fill_pending_order(order, open_price=3690.0, trade_date="2026-06-02")
        assert fill is None
        assert reason == "EXPIRED · opened below stop"


# ── WS1: Deterministic Exits ─────────────────────────────────────────────────

class TestDeterministicExits:
    def _pos(self, entry=1000.0, stop=950.0, target=1100.0, horizon=5) -> Position:
        return Position(
            ticker="INFY",
            sector="IT",
            qty=50,
            avg_price=entry,
            entry_date="2026-06-01",
            days_held=0,
            stop_loss_price=stop,
            target_price=target,
            horizon_days=horizon,
            current_price=entry,
        )

    def test_gap_down_through_stop_fills_at_open(self):
        pos = self._pos()
        bars = [
            {"date": "2026-06-02", "open": 930.0, "high": 945.0, "low": 920.0, "close": 940.0},
        ]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        assert trig.reason == "STOP_HIT"
        assert trig.gapped is True
        assert trig.exit_price == 930.0

    def test_same_day_stop_and_target_resolves_to_stop(self):
        pos = self._pos(entry=1000.0, stop=950.0, target=1100.0)
        bars = [
            {"date": "2026-06-02", "open": 1005.0, "high": 1120.0, "low": 940.0, "close": 1080.0},
        ]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        assert trig.reason == "STOP_HIT"
        assert trig.gapped is False
        assert trig.exit_price == 950.0

    def test_target_hit_exits_at_target(self):
        pos = self._pos(entry=1000.0, stop=950.0, target=1100.0)
        bars = [
            {"date": "2026-06-02", "open": 1010.0, "high": 1105.0, "low": 990.0, "close": 1095.0},
        ]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        assert trig.reason == "TARGET_HIT"
        assert trig.exit_price == 1100.0

    def test_time_exit_at_horizon(self):
        pos = self._pos(entry=1000.0, stop=950.0, target=1100.0, horizon=3)
        bars = [
            {"date": "2026-06-01", "open": 1000.0, "high": 1020.0, "low": 980.0, "close": 1010.0},
            {"date": "2026-06-02", "open": 1010.0, "high": 1030.0, "low": 990.0, "close": 1020.0},
            {"date": "2026-06-03", "open": 1020.0, "high": 1040.0, "low": 995.0, "close": 1035.0},
        ]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        assert trig.reason == "TIME_EXIT"
        assert trig.exit_date == "2026-06-03"
        assert trig.exit_price == 1035.0

    def test_running_exit_twice_is_noop(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        pos = self._pos()
        ledger.positions["INFY"] = pos
        ledger.cash_inr = 1_000_000.0 - 50 * 1000.0

        bars = [{"date": "2026-06-02", "open": 1010.0, "high": 1105.0, "low": 990.0, "close": 1095.0}]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        fill1 = execute_exit(ledger, pos, trig)
        assert fill1 is not None
        cash_after_first = ledger.cash_inr

        # Second run on closed position
        trig2 = evaluate_exit_bars(pos, bars)
        assert trig2 is None
        assert ledger.cash_inr == cash_after_first
        assert ledger.positions["INFY"].status == "TARGET_HIT"

    def test_hand_checked_replay_reconciles_to_rupee(self):
        """
        Hand-checked 3-day replay:
        Day 1 (2026-06-02): Queued order for 100 shares @ open 500.00 (stop=475, target=560)
          - Fill price = 500 * 1.0003 = 500.15
          - Trade value = 50,015.00
          - Cash = 1,000,000 - (50,015 + total_buy_cost)
        Day 2 (2026-06-03): Missed run day (high=520, low=490, close=510) -> still open
        Day 3 (2026-06-04): Gap down open=470 -> STOP_HIT @ 470.00
          - Exit fill = 470 * 0.9997 = 469.86
          - Exit TV = 46,986.00
          - Cash = Day1_cash + (46,986.00 - total_sell_cost)
        """
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        order = {
            "symbol": "ITC",
            "qty": 100,
            "entry_low": 495.0,
            "entry_high": 505.0,
            "stop": 475.0,
            "target1": 560.0,
            "horizon_days": 10,
            "sector": "FMCG",
        }
        buy_fill, reason = ledger.fill_pending_order(order, open_price=500.0, trade_date="2026-06-02")
        assert reason is None and buy_fill is not None
        assert buy_fill.fill_price == 500.15

        cash_after_buy = round(1_000_000.0 - buy_fill.trade_value_inr - buy_fill.total_cost_inr, 2)
        assert ledger.cash_inr == cash_after_buy

        pos = ledger.positions["ITC"]
        bars = [
            {"date": "2026-06-02", "open": 500.0, "high": 510.0, "low": 495.0, "close": 505.0},
            {"date": "2026-06-03", "open": 505.0, "high": 520.0, "low": 490.0, "close": 510.0},
            {"date": "2026-06-04", "open": 470.0, "high": 475.0, "low": 465.0, "close": 468.0},
        ]
        trig = evaluate_exit_bars(pos, bars)
        assert trig is not None
        assert trig.exit_date == "2026-06-04"
        assert trig.reason == "STOP_HIT"
        assert trig.gapped is True
        assert trig.exit_price == 470.0

        sell_fill = execute_exit(ledger, pos, trig)
        assert sell_fill is not None
        assert sell_fill.fill_price == 469.86

        expected_final_cash = round(
            cash_after_buy + sell_fill.trade_value_inr - sell_fill.total_cost_inr, 2
        )
        assert ledger.cash_inr == expected_final_cash
        nav = ledger.calculate_nav({})
        assert nav.nav_inr == expected_final_cash
        assert nav.open_positions == 0


# ── WS2: Profile & Effective Rules ───────────────────────────────────────────

class TestProfileAndEffectiveRules:
    def test_merges_profile_and_whitelisted_overrides_only(self):
        prof = InvestorProfile(
            instance_id="test",
            horizon="positional",
            risk_pct=0.02,
            max_positions=8,
            capital_inr=2_000_000.0,
            autopilot_enabled=True,
            slack_enabled=True,
        )
        overrides = {
            "MIN_RR": "2.5",
            "MIN_SCORE": "4.0",
            "CIRCUIT_BREAKER_DRAWDOWN": "0.50",  # NOT whitelisted -> ignored
        }
        rules = get_effective_rules(profile=prof, overrides=overrides)
        assert rules.max_horizon_days == 126
        assert rules.max_stop_pct == 0.15
        assert rules.risk_pct == 0.02
        assert rules.max_open_positions == 8
        assert rules.min_rr == 2.5
        assert rules.min_score == 4.0
        assert rules.circuit_breaker_drawdown == 0.10  # unchanged

    def test_pm_decision_allows_positional_horizon(self):
        d = PMDecision(
            ticker="RELIANCE",
            decision="BUY",
            quantity_shares=10,
            estimated_trade_value_inr=28000.0,
            horizon_days=30,
            target_price=3100.0,
            stop_loss_price=2650.0,
            confidence=0.75,
            primary_thesis="Breakout",
            kill_conditions=["Close below 2650"],
            agent_agreement="HIGH",
            estimated_cost_bps=28.0,
            risk_reward_ratio=2.0,
        )
        assert d.horizon_days == 30


# ── WS3: Deterministic Levels & Sizing ───────────────────────────────────────

class TestLevelsAndSizing:
    def _sample_bars(self) -> list[dict]:
        # 25-day steady uptrend series
        bars = []
        base = 1000.0
        for i in range(25):
            o = base + i * 4.0
            h = o + 18.0
            l = o - 12.0
            c = o + 8.0
            bars.append({"date": f"2026-05-{i+1:02d}", "open": o, "high": h, "low": l, "close": c})
        return bars

    def test_levels_are_deterministic(self):
        bars = self._sample_bars()
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, capital_inr=1_000_000.0))
        res1 = compute_levels_and_size(bars, nav_inr=1_000_000.0, rules=rules, llm_stop=1050.0, llm_target=1200.0)
        res2 = compute_levels_and_size(bars, nav_inr=1_000_000.0, rules=rules, llm_stop=1050.0, llm_target=1200.0)
        assert res1.as_dict() == res2.as_dict()
        assert res1.entry_low <= res1.entry_high
        assert res1.stop_loss < res1.entry_high
        assert res1.target1 > res1.entry_high
        assert res1.target2 >= res1.target1
        assert res1.qty > 0
        assert res1.position_value_inr <= 1_000_000.0 * rules.autopilot_max_position_pct + res1.entry_high
        assert res1.llm_suggested_stop == 1050.0
        assert res1.stop_diff_pct is not None
