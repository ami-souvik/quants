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
