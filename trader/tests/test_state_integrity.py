"""
Unit tests verifying state-integrity fixes W1..W12 (offline, no real Postgres needed).
Real Postgres integration tests live in test_postgres_integration.py.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from trader.ledger.exits import ExitTrigger, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.orchestration.runner import _load_ledger
from trader.orchestration.steps.exits_step import run_exits_step
from trader.orchestration.steps.mark import run_mark_step
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.storage import postgres
from trader.wallet import PaperWallet


def _mock_conn_capture():
    """Return (mock_conn, executed_statements) capturing SQL and params."""
    executed: list[tuple[str, tuple | None]] = []
    cur = MagicMock()
    cur.rowcount = 1
    cur.fetchone.return_value = None
    cur.fetchall.return_value = []

    def _exec(sql, params=None, **kwargs):
        executed.append((sql, params))

    cur.execute.side_effect = _exec
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, executed, cur


class TestW1WeekendHolidayRestore:
    def test_load_ledger_restores_friday_nav_on_monday(self):
        friday_nav = {"date": "2026-06-05", "nav_inr": 985_000.0, "cash_inr": 800_000.0, "peak_nav_inr": 1_020_000.0}
        open_pos = [{
            "ticker": "TCS", "sector": "IT", "qty": 50, "avg_price": 3700.0,
            "entry_date": "2026-06-04", "days_held": 1, "stop_loss_price": 3550.0,
            "target_price": 4050.0, "horizon_days": 5, "current_price": 3700.0, "status": "OPEN",
        }]
        with patch("trader.orchestration.runner.postgres.get_latest_nav_before", return_value=friday_nav) as m_prev, \
             patch("trader.orchestration.runner.postgres.get_open_positions", return_value=open_pos):
            ledger = _load_ledger("2026-06-08")  # Monday

        m_prev.assert_called_once_with("2026-06-08")
        assert ledger.cash_inr == 800_000.0
        assert ledger.peak_nav_inr == 1_020_000.0
        assert "TCS" in ledger.positions and ledger.positions["TCS"].qty == 50

    def test_mark_step_uses_latest_nav_before_for_daily_return(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-08")
        db = MagicMock()
        db.get_latest_nav_before.return_value = {"date": "2026-06-05", "nav_inr": 990_000.0}
        db.get_nav_history.return_value = []
        rules = get_effective_rules(InvestorProfile())
        res = run_mark_step(
            trade_date="2026-06-08",
            ledger=ledger,
            holding_prices={},
            rules=rules,
            db=db,
            persist_nav=False,
        )
        db.get_latest_nav_before.assert_called_once_with("2026-06-08")
        assert res.nav_snapshot.daily_return_pct == round((1_000_000.0 - 990_000.0) / 990_000.0 * 100, 4)


class TestW2PositionsPersistenceAndSlotBypass:
    def test_put_position_persists_all_lifecycle_columns(self):
        conn, executed, _ = _mock_conn_capture()
        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, instance_id="instA")), \
             patch("trader.storage.postgres._get_connection", return_value=conn):
            postgres.put_position({
                "ticker": "INFY", "qty": 0, "avg_price": 1500.0, "days_held": 3,
                "current_price": 1440.0, "stop_loss_price": 1450.0, "target_price": 1620.0,
                "entry_date": "2026-06-01", "entry_fill_date": "2026-06-02",
                "horizon_days": 5, "sector": "IT", "is_closed": True,
                "status": "STOP_HIT", "exit_reason": "STOP_HIT",
                "exit_date": "2026-06-05", "exit_price": 1440.0,
                "realised_pnl_inr": -620.0, "r_multiple": -1.2,
            })

        sql, params = executed[0]
        for col in ("status", "exit_reason", "entry_fill_date", "exit_date", "exit_price", "realised_pnl_inr", "r_multiple"):
            assert col in sql
        assert "STOP_HIT" in params
        assert "instA" in params
        assert -620.0 in params
        assert -1.2 in params

    def test_exits_step_removes_closed_position_from_in_memory_dict(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        ledger.positions["INFY"] = Position(
            ticker="INFY", sector="IT", qty=10, avg_price=1000.0,
            entry_date="2026-06-01", days_held=0, stop_loss_price=950.0,
            target_price=1100.0, horizon_days=5, current_price=1000.0,
        )
        db = MagicMock()
        run_exits_step(
            trade_date="2026-06-02",
            ledger=ledger,
            db=db,
            fetch_bars_fn=lambda s: [{"date": "2026-06-02", "open": 990.0, "high": 1000.0, "low": 940.0, "close": 960.0}],
        )
        assert "INFY" not in ledger.positions
        db.put_position.assert_called_once()

    def test_slot_limit_not_bypassed_by_closed_position_in_dict(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-05")
        # 5 open positions filling all 5 slots
        for i, sym in enumerate(["A", "B", "C", "D", "E"]):
            ledger.positions[sym] = Position(
                ticker=sym, sector=f"S{i}", qty=10, avg_price=100.0,
                entry_date="2026-06-01", days_held=1, stop_loss_price=90.0,
                target_price=120.0, current_price=100.0,
            )
        # Closed position for TCS still present in dict (qty=0)
        ledger.positions["TCS"] = Position(
            ticker="TCS", sector="IT", qty=0, avg_price=3000.0,
            entry_date="2026-05-20", days_held=2, stop_loss_price=2900.0,
            target_price=3200.0, status="STOP_HIT",
        )
        fill, reason = ledger.fill_pending_order(
            {"id": 99, "symbol": "TCS", "qty": 5, "entry_high": 3050.0, "stop": 2950.0, "target1": 3300.0},
            open_price=3000.0,
            max_positions=5,
        )
        assert fill is None
        assert reason == "EXPIRED · portfolio limit or cash"


class TestW3DeterministicIdsAndPutTrade:
    def test_put_trade_persists_reason_instance_and_trade_date(self):
        conn, executed, _ = _mock_conn_capture()
        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, instance_id="instB")), \
             patch("trader.storage.postgres._get_connection", return_value=conn):
            postgres.put_trade({
                "trade_id": "abc123", "trade_date": "2026-06-02", "ticker": "tcs",
                "side": "SELL", "qty": 10, "price": 3800.0, "trade_value_inr": 38000.0,
                "cost_inr": 50.0, "reason": "STOP_HIT",
            })
        sql, params = executed[0]
        assert "reason" in sql and "instance_id" in sql
        assert "instB" in params
        assert "2026-06-02" in params
        assert "STOP_HIT" in params

    def test_deterministic_trade_and_wallet_ids_across_reruns(self):
        def _run_once():
            txs = []
            w = PaperWallet(1_000_000.0, on_transaction=txs.append)
            ledger = PaperTradingLedger(
                cash_inr=1_000_000.0, positions={}, peak_nav_inr=1_000_000.0,
                initial_capital_inr=1_000_000.0, trade_date="2026-06-02", wallet=w,
            )
            fill, _ = ledger.fill_pending_order(
                {"id": 42, "symbol": "TCS", "qty": 10, "entry_high": 3850.0, "stop": 3700.0, "target1": 4150.0},
                open_price=3820.0, trade_date="2026-06-02",
            )
            ex = execute_exit(ledger, ledger.positions["TCS"], ExitTrigger(
                ticker="TCS", exit_date="2026-06-04", exit_price=4150.0, reason="TARGET_HIT", days_held=2,
            ))
            return fill.trade_id, ex.trade_id, [t.tx_id for t in txs]

        r1 = _run_once()
        r2 = _run_once()
        assert r1 == r2
        assert r1[0] != r1[1]
        assert len(set(r1[2])) == 2


class TestW4PendingOrderGuardsAndCancel:
    def test_put_pending_order_conflict_guards_queued_status(self):
        conn, executed, _ = _mock_conn_capture()
        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, instance_id="main")), \
             patch("trader.storage.postgres._get_connection", return_value=conn):
            postgres.put_pending_order({
                "created_date": "2026-06-02", "symbol": "TCS", "qty": 10,
                "entry_low": 3800, "entry_high": 3850, "stop": 3700, "target1": 4150,
            })
        sql, _ = executed[0]
        assert "WHERE pending_orders.status = 'QUEUED'" in sql

    def test_cancel_queued_orders_sets_cancelled_status(self):
        conn, executed, cur = _mock_conn_capture()
        cur.fetchall.return_value = [{"id": 1, "status": "CANCELLED"}]
        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, instance_id="main")), \
             patch("trader.storage.postgres._get_connection", return_value=conn):
            rows = postgres.cancel_queued_orders("CANCELLED · autopilot disabled")
        sql, params = executed[0]
        assert "SET status = 'CANCELLED'" in sql
        assert "WHERE instance_id = %s AND status = 'QUEUED'" in sql
        assert params == ("CANCELLED · autopilot disabled", "main")
        assert len(rows) == 1


class TestW5ToW8AccountingCorrectness:
    def test_w5_no_slippage_double_count_worked_example(self):
        """
        Worked example: BUY 100 @ ₹1,000 open.
        - fill_price = 1000 * 1.0003 = ₹1,000.30 (slippage baked in = ₹30.00)
        - trade_value = ₹100,030.00
        - regulatory_cost (CNC BUY) = STT 100.03 + txn 2.9709 + SEBI 0.1000 + stamp 15.00 + GST 0.55 = ₹118.65
        - total_cost_inr MUST equal ₹118.65 (NOT ₹148.65)
        - cash after BUY = 1,000,000 - 100,030.00 - 118.65 = ₹899,851.35
        """
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        fill, reason = ledger.fill_pending_order(
            {"id": 1, "symbol": "TCS", "qty": 100, "entry_high": 1005.0, "stop": 950.0, "target1": 1120.0},
            open_price=1000.0,
            trade_date="2026-06-02",
        )
        assert reason is None and fill is not None
        assert fill.fill_price == 1000.30
        assert fill.trade_value_inr == 100_030.00
        assert fill.slippage_inr == 30.00
        assert fill.total_cost_inr == fill.regulatory_cost_inr
        assert ledger.cash_inr == round(1_000_000.0 - fill.trade_value_inr - fill.regulatory_cost_inr, 2)
        # Double-counting would have deducted an extra ₹30.00
        assert ledger.cash_inr - (1_000_000.0 - fill.trade_value_inr - fill.regulatory_cost_inr - fill.slippage_inr) == 30.00

    def test_w6_drawdown_negative_and_peak_nav_persisted(self):
        from trader.review.portfolio import analyze_performance

        ledger = PaperTradingLedger.from_snapshot(
            nav_item={"cash_inr": 900_000.0, "nav_inr": 900_000.0, "peak_nav_inr": 1_050_000.0},
            position_items=[],
            trade_date="2026-06-03",
        )
        snap = ledger.calculate_nav({})
        assert snap.peak_nav_inr == 1_050_000.0
        assert snap.drawdown_pct == round((900_000.0 - 1_050_000.0) / 1_050_000.0 * 100, 4)
        assert snap.drawdown_pct < 0
        cb = ledger.check_circuit_breakers("TCS", False, 0.0)
        assert cb.drawdown_triggered is True

        perf = analyze_performance(
            nav_history=[
                {"date": "2026-06-01", "nav_inr": 1_050_000.0, "cash_inr": 1_050_000.0, "drawdown_pct": 0.0},
                {"date": "2026-06-02", "nav_inr": 945_000.0, "cash_inr": 945_000.0, "drawdown_pct": -10.0},
                {"date": "2026-06-03", "nav_inr": 980_000.0, "cash_inr": 980_000.0, "drawdown_pct": -6.6667},
            ],
            capital_inr=1_000_000.0,
        )
        assert perf["max_drawdown_pct"] == -10.0

    def test_w7_unrealized_pnl_computed_in_open_positions_as_dicts(self):
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        ledger.positions["TCS"] = Position(
            ticker="TCS", sector="IT", qty=10, avg_price=3000.0,
            entry_date="2026-06-01", days_held=1, stop_loss_price=2900.0,
            target_price=3300.0, current_price=3150.0,
        )
        rows = ledger.open_positions_as_dicts()
        assert len(rows) == 1
        assert rows[0]["unrealized_pnl_inr"] == 1500.0
        assert rows[0]["unrealized_pnl_pct"] == 5.0

    def test_w8_canonical_realised_pnl_matches_cash_delta(self):
        from trader.ledger.exits import compute_realised_pnl_inr

        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        start_cash = ledger.cash_inr
        buy_fill, _ = ledger.fill_pending_order(
            {"id": 7, "symbol": "INFY", "qty": 50, "entry_high": 1520.0, "stop": 1440.0, "target1": 1650.0},
            open_price=1500.0,
            trade_date="2026-06-02",
        )
        pos = ledger.positions["INFY"]
        assert pos.entry_cost_inr == buy_fill.total_cost_inr
        exit_fill = execute_exit(ledger, pos, ExitTrigger(
            ticker="INFY", exit_date="2026-06-05", exit_price=1650.0, reason="TARGET_HIT", days_held=3,
        ))
        expected = compute_realised_pnl_inr(
            entry_avg_price=pos.avg_price,
            qty=50,
            exit_price=exit_fill.fill_price,
            exit_cost_inr=exit_fill.total_cost_inr,
            entry_cost_inr=buy_fill.total_cost_inr,
        )
        assert pos.realised_pnl_inr == expected
        assert round(ledger.cash_inr - start_cash, 2) == expected


class TestW9ToW12GateLocksAuthAndSplits:
    def test_w9_decide_step_blocks_stale_circuit_locked_and_existing_daily_entries(self):
        from trader.discovery.calendar import EventCheckResult
        from trader.discovery.scanner import Candidate
        from trader.orchestration.steps.decide import run_decide_step

        rules = get_effective_rules(InvestorProfile())
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        stale_bars = [
            {"date": f"2026-05-{i+1:02d}", "open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0, "volume": 500_000}
            for i in range(25)
        ]
        locked_bars = [
            *stale_bars,
            {"date": "2026-06-02", "open": 105.0, "high": 105.0, "low": 105.0, "close": 105.0, "volume": 10_000},
        ]
        cands = [
            Candidate(symbol="STALE", name="Stale Co", sector="IT", trigger="breakout", watch_out="", already_ran=False, avg_traded_value_cr=50.0),
            Candidate(symbol="LOCKED", name="Locked Co", sector="Auto", trigger="breakout", watch_out="", already_ran=False, avg_traded_value_cr=50.0),
        ]
        states = {
            "STALE": {"market_data": {"bars": stale_bars, "latest_bar_date": "2026-05-25", "avg_traded_value_cr": 50.0}, "pm_samples": ["BUY", "BUY", "BUY"], "pm_output": {}, "scorecard_output": {"weighted_total": 4.2}},
            "LOCKED": {"market_data": {"bars": locked_bars, "latest_bar_date": "2026-06-02", "avg_traded_value_cr": 50.0}, "pm_samples": ["BUY", "BUY", "BUY"], "pm_output": {}, "scorecard_output": {"weighted_total": 4.2}},
        }
        db = MagicMock()
        db.get_pending_orders.return_value = [
            {"created_date": "2026-06-02", "symbol": "TCS", "sector": "IT"},
            {"created_date": "2026-06-02", "symbol": "HDFCBANK", "sector": "Banks"},
        ]
        db.get_trades_for_date.return_value = []
        res = run_decide_step(
            trade_date="2026-06-02", rules=rules, ledger=ledger, candidates=cands,
            ticker_states=states, daily_llm_cost_usd=0.05, weekly_return_pct=0.0,
            stopped_out_dates={}, db=db,
            event_check_fn=lambda _s: EventCheckResult(True, False),
            restriction_status_fn=lambda _s: "CLEAR",
        )
        by_sym = {g.symbol: g for g in res.gate_results}
        assert "G11" in by_sym["STALE"].failing_rules
        assert "G11" in by_sym["LOCKED"].failing_rules
        assert "G12" in by_sym["STALE"].failing_rules
        assert "G12" in by_sym["LOCKED"].failing_rules

    def test_w10_advisory_lock_key_deterministic_and_blocks_when_held(self):
        k1 = postgres._advisory_lock_key("main", "daily_run")
        k2 = postgres._advisory_lock_key("main", "daily_run")
        k3 = postgres._advisory_lock_key("other", "daily_run")
        assert k1 == k2 and k1 != k3
        assert -(2**63) <= k1 < 2**63

        conn, executed, cur = _mock_conn_capture()
        cur.fetchone.return_value = {"locked": False}
        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, is_mock=False, instance_id="main")), \
             patch("trader.storage.postgres._get_connection", return_value=conn):
            with postgres.advisory_lock("daily_run") as acq:
                assert acq is False
        assert any("pg_try_advisory_lock" in sql for sql, _ in executed)
        assert not any("pg_advisory_unlock" in sql for sql, _ in executed)

    def test_w12_unified_corporate_action_threshold(self):
        from trader.config.screen import CORPORATE_ACTION_THRESHOLD, ScreenConfig
        from trader.ingestion.bhavcopy import SPLIT_THRESHOLD
        from trader.data.eod_store import detect_corporate_actions

        assert CORPORATE_ACTION_THRESHOLD == 0.03
        assert SPLIT_THRESHOLD == CORPORATE_ACTION_THRESHOLD
        assert ScreenConfig().corporate_action_diff_threshold == CORPORATE_ACTION_THRESHOLD
        # 2.5% diff should NOT trigger under unified 3% threshold
        evs = detect_corporate_actions({"TCS": 1000.0}, [{"symbol": "TCS", "prev_close": 975.0}], "2026-06-02")
        assert evs == []
        # 50% split MUST trigger
        evs2 = detect_corporate_actions({"TCS": 1000.0}, [{"symbol": "TCS", "prev_close": 500.0}], "2026-06-02")
        assert len(evs2) == 1


