"""
Phase 1 tests: simulate_fill quarantine source-scan + unit tests for Steps 0-3.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import Settings
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.orchestration.steps.exits_step import run_exits_step
from trader.orchestration.steps.mark import run_mark_step
from trader.orchestration.steps.preflight import run_preflight
from trader.orchestration.steps.settle_orders import settle_queued_orders


def test_orchestration_never_calls_simulate_fill():
    orch_dir = Path(__file__).resolve().parent.parent / "orchestration"
    for py_file in orch_dir.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert "simulate_fill" not in text, f"Found simulate_fill in {py_file}"


class TestStep0Preflight:
    def test_stale_data_emits_data_stale_and_aborts(self):
        db = MagicMock()
        db.daily_run_already_completed.return_value = False
        s = Settings(paper_trading_mode=True, is_mock=False)

        res = run_preflight(
            trade_date="2026-06-02",
            db=db,
            load_ledger_fn=lambda d: PaperTradingLedger.from_scratch(d),
            fetch_ref_bars_fn=lambda d: [{"date": "2026-06-01", "close": 24000.0}],
            settings=s,
        )
        assert res.should_run is False
        assert res.skip_reason == "STALE_DATA"
        assert len(res.alerts) == 1
        assert res.alerts[0].kind == "DATA_STALE"

    def test_preflight_passes_when_today_bar_present(self):
        db = MagicMock()
        db.daily_run_already_completed.return_value = False
        db.get_profile.return_value = None
        db.get_rule_overrides.return_value = {}
        db.get_lessons.return_value = []
        db.get_pending_orders.return_value = []
        s = Settings(paper_trading_mode=True, is_mock=False)

        res = run_preflight(
            trade_date="2026-06-02",
            db=db,
            load_ledger_fn=lambda d: PaperTradingLedger.from_scratch(d),
            fetch_ref_bars_fn=lambda d: [{"date": "2026-06-02", "close": 24100.0}],
            settings=s,
        )
        assert res.should_run is True
        assert res.ledger is not None


class TestStep1SettleOrders:
    def test_fills_queued_order_and_guards_duplicate(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        db = MagicMock()
        db.update_pending_order_status.return_value = {"id": 1, "status": "FILLED"}

        order = {
            "id": 1,
            "created_date": "2026-06-01",
            "symbol": "TCS",
            "qty": 10,
            "entry_low": 3800.0,
            "entry_high": 3850.0,
            "stop": 3700.0,
            "target1": 4150.0,
            "horizon_days": 10,
            "sector": "IT",
        }
        res = settle_queued_orders(
            trade_date="2026-06-02",
            ledger=ledger,
            queued_orders=[order],
            max_open_positions=5,
            db=db,
            fetch_bars_fn=lambda sym: [{"date": "2026-06-02", "open": 3820.0, "high": 3860.0, "low": 3800.0, "close": 3840.0}],
        )
        assert len(res.fills) == 1
        assert res.alerts[0].kind == "FILL_BUY"
        db.put_trade.assert_called_once()

    def test_expires_no_data_after_two_days(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-03")
        db = MagicMock()
        order = {
            "id": 2,
            "created_date": "2026-06-01",
            "symbol": "SUSPENDED",
            "qty": 10,
            "entry_low": 100.0,
            "entry_high": 105.0,
            "stop": 95.0,
            "target1": 120.0,
        }
        res = settle_queued_orders(
            trade_date="2026-06-03",
            ledger=ledger,
            queued_orders=[order],
            max_open_positions=5,
            db=db,
            fetch_bars_fn=lambda sym: [],
        )
        assert res.expired_symbols == ["SUSPENDED"]
        assert res.alerts[0].kind == "ORDER_EXPIRED"


class TestStep2ExitsAndStep3Mark:
    def test_step2_records_stop_out_and_step3_checks_weekly_brake(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        ledger.positions["INFY"] = Position(
            ticker="INFY", sector="IT", qty=10, avg_price=1000.0,
            entry_date="2026-06-01", days_held=0, stop_loss_price=950.0,
            target_price=1100.0, horizon_days=5, current_price=1000.0,
        )
        ledger.cash_inr = 990_000.0
        db = MagicMock()

        ex_res = run_exits_step(
            trade_date="2026-06-02",
            ledger=ledger,
            db=db,
            fetch_bars_fn=lambda s: [{"date": "2026-06-02", "open": 990.0, "high": 1000.0, "low": 940.0, "close": 960.0}],
        )
        assert len(ex_res.exits) == 1
        assert ex_res.stopped_out_dates == {"INFY": "2026-06-02"}
        assert ex_res.alerts[0].kind == "STOP_HIT"

        # Step 3: simulate weekly loss > 3%
        db.get_nav_history.return_value = [{"date": "2026-05-29", "nav_inr": 1_050_000.0}]
        db.get_latest_nav_before.return_value = {"nav_inr": 1_000_000.0}
        rules = get_effective_rules(InvestorProfile())
        mark_res = run_mark_step(
            trade_date="2026-06-02",
            ledger=ledger,
            holding_prices={},
            rules=rules,
            db=db,
            persist_nav=True,
        )
        assert mark_res.weekly_loss_brake_tripped is True
        assert any(a.kind == "WEEKLY_LOSS_BRAKE" for a in mark_res.alerts)


def test_graph_agents_unpacking_matches_tuple_length():
    from trader.orchestration.graph import _agents
    agents = _agents()
    assert len(agents) == 6
    news_agent, *_ = agents
    _, tech_agent, *_ = agents
    _, _, fund_agent, *_ = agents
    _, _, _, bb_agent, *_ = agents
    _, _, _, _, pm_agent, _ = agents
    *_, scorecard_agent = agents
    assert news_agent is agents[0]
    assert tech_agent is agents[1]
    assert fund_agent is agents[2]
    assert bb_agent is agents[3]
    assert pm_agent is agents[4]
    assert scorecard_agent is agents[5]
