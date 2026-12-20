"""
Real-Postgres integration tests (W15).

Skipped cleanly when TEST_DATABASE_URL is not set.
To run locally:
  docker compose up -d
  psql postgresql://postgres:password@localhost:5432/quants_test -f supabase/schema.sql
  for f in supabase/migrations/0*.sql; do psql postgresql://postgres:password@localhost:5432/quants_test -f "$f"; done
  TEST_DATABASE_URL=postgresql://postgres:password@localhost:5432/quants_test uv run pytest trader/tests/test_postgres_integration.py -v
"""
from __future__ import annotations

import os

import pytest

from trader.config.settings import get_settings
from trader.ledger.exits import ExitTrigger, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.orchestration.runner import _load_ledger
from trader.orchestration.steps.exits_step import run_exits_step
from trader.orchestration.steps.settle_orders import settle_queued_orders
from trader.storage import postgres

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL,
    reason="TEST_DATABASE_URL not set; skipping real-Postgres integration tests",
)


@pytest.fixture(autouse=True)
def _clean_db(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("INSTANCE_ID", "test_inst")
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("IS_MOCK", "false")
    get_settings.cache_clear()

    import psycopg
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                TRUNCATE TABLE
                    positions, trades, pending_orders, wallet_transactions,
                    nav_history, portfolio_metrics, daily_reports, daily_logs,
                    decisions, alerts, gate_results, gate_evaluations,
                    run_context, run_funnel, watchlist_entries, research_reports
                RESTART IDENTITY CASCADE;
                """
            )
        conn.commit()
    yield
    get_settings.cache_clear()


def test_monday_restore_after_friday_run():
    postgres.put_nav({
        "date": "2026-06-05",  # Friday
        "nav_inr": 985_000.0,
        "cash_inr": 800_000.0,
        "equity_value_inr": 185_000.0,
        "drawdown_pct": -3.4314,
        "peak_nav_inr": 1_020_000.0,
    })
    postgres.put_position({
        "ticker": "TCS", "sector": "IT", "qty": 50, "avg_price": 3700.0,
        "entry_date": "2026-06-04", "days_held": 1, "stop_loss_price": 3550.0,
        "target_price": 4050.0, "horizon_days": 5, "current_price": 3700.0,
        "status": "OPEN", "is_closed": False, "entry_cost_inr": 219.50,
    })

    ledger = _load_ledger("2026-06-08")  # Monday
    assert ledger.cash_inr == 800_000.0
    assert ledger.peak_nav_inr == 1_020_000.0
    assert "TCS" in ledger.positions
    assert ledger.positions["TCS"].qty == 50
    assert ledger.positions["TCS"].entry_cost_inr == 219.50


def test_restore_after_holiday_gap():
    postgres.put_nav({
        "date": "2026-01-23",  # Friday before Republic Day (Mon 2026-01-26)
        "nav_inr": 1_040_000.0,
        "cash_inr": 940_000.0,
        "equity_value_inr": 100_000.0,
        "drawdown_pct": 0.0,
        "peak_nav_inr": 1_040_000.0,
    })
    ledger = _load_ledger("2026-01-27")  # Tuesday
    assert ledger.cash_inr == 940_000.0
    assert ledger.peak_nav_inr == 1_040_000.0


def test_put_position_full_column_round_trip():
    postgres.put_position({
        "ticker": "INFY", "sector": "IT", "qty": 10, "avg_price": 1500.0,
        "entry_date": "2026-06-01", "entry_fill_date": "2026-06-02",
        "days_held": 2, "current_price": 1530.0, "unrealized_pnl_inr": 300.0,
        "unrealized_pnl_pct": 2.0, "stop_loss_price": 1440.0,
        "target_price": 1650.0, "horizon_days": 5, "status": "OPEN",
        "is_closed": False, "entry_cost_inr": 17.85,
    })
    postgres.put_position({
        "ticker": "INFY", "sector": "IT", "qty": 0, "avg_price": 1500.0,
        "entry_date": "2026-06-01", "entry_fill_date": "2026-06-02",
        "days_held": 3, "current_price": 1440.0, "unrealized_pnl_inr": 0.0,
        "unrealized_pnl_pct": 0.0, "stop_loss_price": 1440.0,
        "target_price": 1650.0, "horizon_days": 5, "status": "STOP_HIT",
        "exit_reason": "STOP_HIT", "exit_date": "2026-06-04",
        "exit_price": 1440.0, "realised_pnl_inr": -635.0, "r_multiple": -1.0,
        "is_closed": True, "entry_cost_inr": 17.85,
    })
    closed = postgres.get_closed_positions()
    assert len(closed) == 1
    row = closed[0]
    assert row["status"] == "STOP_HIT"
    assert row["exit_reason"] == "STOP_HIT"
    assert str(row["exit_date"])[:10] == "2026-06-04"
    assert float(row["exit_price"]) == 1440.0
    assert float(row["realised_pnl_inr"]) == -635.0
    assert float(row["r_multiple"]) == -1.0
    assert float(row["entry_cost_inr"]) == 17.85
    assert str(row["entry_fill_date"])[:10] == "2026-06-02"
    assert row["instance_id"] == "test_inst"


def test_reentry_after_stop_out_preserves_both_rows():
    postgres.put_position({
        "ticker": "RELIANCE", "sector": "Energy", "qty": 10, "avg_price": 2500.0,
        "entry_date": "2026-06-01", "horizon_days": 5, "status": "OPEN", "is_closed": False,
    })
    postgres.put_position({
        "ticker": "RELIANCE", "sector": "Energy", "qty": 0, "avg_price": 2500.0,
        "entry_date": "2026-06-01", "exit_date": "2026-06-03", "exit_price": 2400.0,
        "horizon_days": 5, "status": "STOP_HIT", "exit_reason": "STOP_HIT",
        "realised_pnl_inr": -1050.0, "r_multiple": -1.0, "is_closed": True,
    })
    postgres.put_position({
        "ticker": "RELIANCE", "sector": "Energy", "qty": 12, "avg_price": 2550.0,
        "entry_date": "2026-06-10", "horizon_days": 5, "status": "OPEN", "is_closed": False,
    })
    assert len(postgres.get_open_positions()) == 1
    assert len(postgres.get_closed_positions()) == 1
    assert postgres.get_open_positions()[0]["qty"] == 12
    assert postgres.get_closed_positions()[0]["status"] == "STOP_HIT"


def test_rerun_same_step_creates_no_duplicate_trades_or_wallet_rows():
    postgres.put_pending_order({
        "created_date": "2026-06-01", "symbol": "TCS", "qty": 10,
        "entry_low": 3800.0, "entry_high": 3850.0, "stop": 3700.0, "target1": 4150.0,
        "horizon_days": 5, "sector": "IT", "status": "QUEUED",
    })
    order = postgres.get_pending_orders(status="QUEUED")[0]
    bars_fn = lambda _s: [{"date": "2026-06-02", "open": 3820.0, "high": 3850.0, "low": 3810.0, "close": 3840.0}]

    # First run
    l1 = _load_ledger("2026-06-02")
    settle_queued_orders(trade_date="2026-06-02", ledger=l1, queued_orders=[order], max_open_positions=5, db=postgres, fetch_bars_fn=bars_fn)
    # Second run against same order snapshot (simulating partial failure rerun)
    l2 = _load_ledger("2026-06-02")
    settle_queued_orders(trade_date="2026-06-02", ledger=l2, queued_orders=[order], max_open_positions=5, db=postgres, fetch_bars_fn=bars_fn)

    assert len(postgres.get_all_trades()) == 1
    assert len(postgres.get_wallet_transactions(limit=20)) == 1
    assert postgres.get_all_trades()[0]["reason"] == "ENTRY"


def test_pending_order_stays_filled_after_reupsert():
    postgres.put_pending_order({
        "created_date": "2026-06-01", "symbol": "TCS", "qty": 10,
        "entry_low": 3800.0, "entry_high": 3850.0, "stop": 3700.0, "target1": 4150.0,
        "status": "QUEUED",
    })
    oid = postgres.get_pending_orders(status="QUEUED")[0]["id"]
    postgres.update_pending_order_status(oid, "FILLED", filled_date="2026-06-02", filled_price=3821.15)
    # Re-upsert same (instance_id, created_date, symbol) with QUEUED
    postgres.put_pending_order({
        "created_date": "2026-06-01", "symbol": "TCS", "qty": 99,
        "entry_low": 3800.0, "entry_high": 3850.0, "stop": 3700.0, "target1": 4150.0,
        "status": "QUEUED",
    })
    filled = postgres.get_pending_orders(status="FILLED")
    assert len(filled) == 1
    assert filled[0]["qty"] == 10
    assert postgres.get_pending_orders(status="QUEUED") == []


def test_slot_limit_holds_when_closed_symbol_reentered():
    ledger = PaperTradingLedger.from_scratch("2026-06-05")
    for i, sym in enumerate(["A", "B", "C", "D", "E"]):
        ledger.positions[sym] = Position(
            ticker=sym, sector=f"S{i}", qty=10, avg_price=100.0,
            entry_date="2026-06-01", days_held=1, stop_loss_price=90.0,
            target_price=120.0, current_price=100.0,
        )
    ledger.positions["TCS"] = Position(
        ticker="TCS", sector="IT", qty=0, avg_price=3000.0,
        entry_date="2026-05-20", days_held=2, stop_loss_price=2900.0,
        target_price=3200.0, status="STOP_HIT",
    )
    fill, reason = ledger.fill_pending_order(
        {"id": 1, "symbol": "TCS", "qty": 5, "entry_high": 3050.0, "stop": 2950.0, "target1": 3300.0},
        open_price=3000.0,
        max_positions=5,
    )
    assert fill is None
    assert reason == "EXPIRED · portfolio limit or cash"


def test_drawdown_sign_and_persisted_peak():
    postgres.put_nav({
        "date": "2026-06-01", "nav_inr": 1_100_000.0, "cash_inr": 1_100_000.0,
        "equity_value_inr": 0.0, "drawdown_pct": 0.0, "peak_nav_inr": 1_100_000.0,
    })
    ledger = _load_ledger("2026-06-02")
    ledger.cash_inr = 990_000.0
    snap = ledger.calculate_nav({})
    assert snap.peak_nav_inr == 1_100_000.0
    assert snap.drawdown_pct == -10.0


def test_advisory_lock_blocks_second_run():
    with postgres.advisory_lock("daily_run") as first:
        assert first is True
        with postgres.advisory_lock("daily_run") as second:
            assert second is False
    with postgres.advisory_lock("daily_run") as third:
        assert third is True
