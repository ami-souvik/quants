"""
PostgreSQL / Supabase storage helpers for the NSE LLM Trader.

Clean relational table storage with native JSONB support:
  - positions
  - decisions
  - trades
  - nav_history
  - daily_reports
  - daily_logs
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import logging
from datetime import datetime, date
from decimal import Decimal
from typing import Any, Dict, Iterator, List, Optional
from zoneinfo import ZoneInfo
from trader.config.settings import get_settings

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def _get_connection():
    """Create a database connection to Supabase / PostgreSQL."""
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError:
        raise ImportError(
            "psycopg is required for database operations. "
            "Install it via: pip install 'psycopg[binary]'"
        )

    settings = get_settings()
    db_url = settings.database_url
    if not db_url:
        raise ValueError("DATABASE_URL is not configured in settings or environment.")
    # Disable server-side prepared statements for Supabase/PgBouncer transaction poolers
    return psycopg.connect(db_url, row_factory=dict_row, prepare_threshold=None)


def _serialize_for_json(obj: Any) -> Any:
    """Helper to convert Decimals, datetimes, dates to JSON-serializable types."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _serialize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize_for_json(v) for v in obj]
    return obj


def _advisory_lock_key(instance_id: str, job_name: str) -> int:
    """Stable signed 64-bit Postgres advisory lock key for (instance_id, job_name)."""
    digest = hashlib.sha256(f"quants_lock:{instance_id}:{job_name}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


@contextmanager
def advisory_lock(job_name: str, instance_id: str | None = None) -> Iterator[bool]:
    """
    Acquire a session-level Postgres advisory lock (`pg_try_advisory_lock`) for
    `(instance_id, job_name)` on a dedicated connection.

    Yields True if the lock was acquired (or skipped in dry_run/is_mock mode),
    False if another process already holds it. Releases on exit.
    Note: Session-level advisory locks require a session-mode or direct Postgres
    connection (e.g. port 5432), not transaction-mode pooling.
    """
    settings = get_settings()
    if settings.dry_run or settings.is_mock:
        yield True
        return

    inst = _inst(instance_id)
    lock_key = _advisory_lock_key(inst, job_name)
    conn = _get_connection()
    acquired = False
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s) AS locked;", (lock_key,))
            row = cur.fetchone()
            acquired = bool(row["locked"]) if row else False
        conn.commit()
        yield acquired
    finally:
        if acquired:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s);", (lock_key,))
                conn.commit()
            except Exception as exc:
                logger.warning("Failed to release advisory lock %s/%s: %s", inst, job_name, exc)
        try:
            conn.close()
        except Exception:
            pass


# ─── Positions ───────────────────────────────────────────────────────────────

def put_position(item: dict, instance_id: str | None = None) -> None:
    """Upsert a position record into the positions table, persisting all lifecycle columns."""
    settings = get_settings()
    if settings.dry_run:
        logger.debug("[DRY RUN] put_position → %s", item.get("ticker"))
        return

    inst = _inst(instance_id or item.get("instance_id"))
    ticker = str(item.get("ticker", "")).upper()
    qty = int(item.get("qty", 0))
    avg_price = float(item.get("avg_price", 0.0))
    days_held = int(item.get("days_held", 0))
    current_price = float(item["current_price"]) if item.get("current_price") is not None else None
    unrealized_pnl_inr = float(item.get("unrealized_pnl_inr", 0.0))
    unrealized_pnl_pct = float(item.get("unrealized_pnl_pct", 0.0))
    stop_loss_price = float(item.get("stop_loss_price", 0.0))
    target_price = float(item.get("target_price", 0.0))
    kill_conditions = json.dumps(_serialize_for_json(item.get("kill_conditions", [])))
    entry_date = item.get("entry_date")
    horizon_days = int(item.get("horizon_days", 5))
    sector = str(item.get("sector", ""))
    is_closed = bool(item.get("is_closed", False) or qty == 0)
    status = str(item.get("status") or ("TIME_EXIT" if is_closed else "OPEN"))
    if is_closed and status == "OPEN":
        status = str(item.get("exit_reason") or "TIME_EXIT")
    exit_reason = item.get("exit_reason")
    entry_fill_date = item.get("entry_fill_date")
    exit_date = item.get("exit_date")
    exit_price = float(item["exit_price"]) if item.get("exit_price") is not None else None
    realised_pnl_inr = float(item["realised_pnl_inr"]) if item.get("realised_pnl_inr") is not None else None
    r_multiple = float(item["r_multiple"]) if item.get("r_multiple") is not None else None
    entry_cost_inr = float(item.get("entry_cost_inr") or 0.0)
    pos_id = item.get("id")

    params = (
        inst, ticker, qty, avg_price, days_held, current_price,
        unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price, target_price,
        kill_conditions, entry_date, horizon_days, sector, is_closed,
        status, exit_reason, entry_fill_date, exit_date, exit_price,
        realised_pnl_inr, r_multiple, entry_cost_inr,
    )

    with _get_connection() as conn:
        with conn.cursor() as cur:
            if pos_id is not None:
                sql = """
                INSERT INTO positions (
                    id, instance_id, ticker, qty, avg_price, days_held, current_price,
                    unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price, target_price,
                    kill_conditions, entry_date, horizon_days, sector, is_closed,
                    status, exit_reason, entry_fill_date, exit_date, exit_price,
                    realised_pnl_inr, r_multiple, entry_cost_inr, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s::jsonb, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, NOW()
                )
                ON CONFLICT (id) DO UPDATE SET
                    instance_id = EXCLUDED.instance_id,
                    ticker = EXCLUDED.ticker,
                    qty = EXCLUDED.qty,
                    avg_price = EXCLUDED.avg_price,
                    days_held = EXCLUDED.days_held,
                    current_price = EXCLUDED.current_price,
                    unrealized_pnl_inr = EXCLUDED.unrealized_pnl_inr,
                    unrealized_pnl_pct = EXCLUDED.unrealized_pnl_pct,
                    stop_loss_price = EXCLUDED.stop_loss_price,
                    target_price = EXCLUDED.target_price,
                    kill_conditions = EXCLUDED.kill_conditions,
                    entry_date = EXCLUDED.entry_date,
                    horizon_days = EXCLUDED.horizon_days,
                    sector = EXCLUDED.sector,
                    is_closed = EXCLUDED.is_closed,
                    status = EXCLUDED.status,
                    exit_reason = EXCLUDED.exit_reason,
                    entry_fill_date = EXCLUDED.entry_fill_date,
                    exit_date = EXCLUDED.exit_date,
                    exit_price = EXCLUDED.exit_price,
                    realised_pnl_inr = EXCLUDED.realised_pnl_inr,
                    r_multiple = EXCLUDED.r_multiple,
                    entry_cost_inr = EXCLUDED.entry_cost_inr,
                    updated_at = NOW();
                """
                cur.execute(sql, (pos_id, *params))
            elif is_closed:
                # Close existing OPEN row in place so prior closed rows are never overwritten
                cur.execute(
                    """
                    UPDATE positions SET
                        qty = %s,
                        avg_price = %s,
                        days_held = %s,
                        current_price = %s,
                        unrealized_pnl_inr = %s,
                        unrealized_pnl_pct = %s,
                        stop_loss_price = %s,
                        target_price = %s,
                        kill_conditions = %s::jsonb,
                        entry_date = %s,
                        horizon_days = %s,
                        sector = %s,
                        is_closed = %s,
                        status = %s,
                        exit_reason = %s,
                        entry_fill_date = %s,
                        exit_date = %s,
                        exit_price = %s,
                        realised_pnl_inr = %s,
                        r_multiple = %s,
                        entry_cost_inr = %s,
                        updated_at = NOW()
                    WHERE instance_id = %s AND ticker = %s AND status = 'OPEN';
                    """,
                    (
                        qty, avg_price, days_held, current_price,
                        unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price, target_price,
                        kill_conditions, entry_date, horizon_days, sector, is_closed,
                        status, exit_reason, entry_fill_date, exit_date, exit_price,
                        realised_pnl_inr, r_multiple, entry_cost_inr, inst, ticker,
                    ),
                )
                if (cur.rowcount or 0) == 0:
                    cur.execute(
                        """
                        INSERT INTO positions (
                            instance_id, ticker, qty, avg_price, days_held, current_price,
                            unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price, target_price,
                            kill_conditions, entry_date, horizon_days, sector, is_closed,
                            status, exit_reason, entry_fill_date, exit_date, exit_price,
                            realised_pnl_inr, r_multiple, entry_cost_inr, updated_at
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s::jsonb, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, NOW()
                        );
                        """,
                        params,
                    )
            else:
                sql = """
                INSERT INTO positions (
                    instance_id, ticker, qty, avg_price, days_held, current_price,
                    unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price, target_price,
                    kill_conditions, entry_date, horizon_days, sector, is_closed,
                    status, exit_reason, entry_fill_date, exit_date, exit_price,
                    realised_pnl_inr, r_multiple, entry_cost_inr, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s::jsonb, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, NOW()
                )
                ON CONFLICT (instance_id, ticker) WHERE status = 'OPEN' DO UPDATE SET
                    qty = EXCLUDED.qty,
                    avg_price = EXCLUDED.avg_price,
                    days_held = EXCLUDED.days_held,
                    current_price = EXCLUDED.current_price,
                    unrealized_pnl_inr = EXCLUDED.unrealized_pnl_inr,
                    unrealized_pnl_pct = EXCLUDED.unrealized_pnl_pct,
                    stop_loss_price = EXCLUDED.stop_loss_price,
                    target_price = EXCLUDED.target_price,
                    kill_conditions = EXCLUDED.kill_conditions,
                    entry_date = EXCLUDED.entry_date,
                    horizon_days = EXCLUDED.horizon_days,
                    sector = EXCLUDED.sector,
                    is_closed = EXCLUDED.is_closed,
                    status = EXCLUDED.status,
                    exit_reason = EXCLUDED.exit_reason,
                    entry_fill_date = EXCLUDED.entry_fill_date,
                    exit_date = EXCLUDED.exit_date,
                    exit_price = EXCLUDED.exit_price,
                    realised_pnl_inr = EXCLUDED.realised_pnl_inr,
                    r_multiple = EXCLUDED.r_multiple,
                    entry_cost_inr = EXCLUDED.entry_cost_inr,
                    updated_at = NOW();
                """
                cur.execute(sql, params)
        conn.commit()


def get_position(ticker: str, date_str: str | None = None, instance_id: str | None = None) -> dict | None:
    """Fetch open position for a ticker within an instance. Returns None if not found or closed."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM positions WHERE instance_id = %s AND ticker = %s AND status = 'OPEN' AND is_closed = FALSE;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, ticker.upper()))
            row = cur.fetchone()
            if row:
                row = _serialize_for_json(row)
            return row


def get_open_positions(instance_id: str | None = None) -> list[dict]:
    """Return all currently open positions (status = 'OPEN', is_closed = false, qty > 0)."""
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM positions
    WHERE instance_id = %s AND status = 'OPEN' AND is_closed = FALSE AND qty > 0
    ORDER BY ticker ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst,))
            rows = cur.fetchall()
            return [_serialize_for_json(r) for r in rows]


def delete_position(ticker: str, instance_id: str | None = None) -> None:
    """Mark an open position as closed."""
    settings = get_settings()
    if settings.dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    UPDATE positions
    SET is_closed = TRUE, qty = 0, status = COALESCE(exit_reason, 'CANCELLED'), updated_at = NOW()
    WHERE instance_id = %s AND ticker = %s AND status = 'OPEN';
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, ticker.upper()))
        conn.commit()


# ─── Decisions ───────────────────────────────────────────────────────────────

def put_decision(item: dict, instance_id: str | None = None) -> None:
    """Insert or update an agent decision."""
    settings = get_settings()
    if settings.dry_run:
        return

    inst = _inst(instance_id or item.get("instance_id"))
    date_val = item.get("date") or (item.get("PK", "").removeprefix("DATE#") if "PK" in item else None)
    ticker = item.get("ticker", "")
    agent = item.get("agent", "")
    model = item.get("model")

    if not ticker and "SK" in item:
        parts = item["SK"].split("#")
        if len(parts) >= 4:
            ticker = parts[1]
            agent = parts[3]

    clean_item = _serialize_for_json(item)

    sql = """
    INSERT INTO decisions (instance_id, date, ticker, agent, model, decision_data, created_at)
    VALUES (%s, %s, %s, %s, %s, %s::jsonb, NOW())
    ON CONFLICT (instance_id, date, ticker, agent) DO UPDATE SET
        model = EXCLUDED.model,
        decision_data = EXCLUDED.decision_data,
        created_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_val, ticker, agent, model, json.dumps(clean_item)))
        conn.commit()


def get_decision(date_str: str, ticker: str, agent: str, instance_id: str | None = None) -> dict | None:
    """Fetch a single agent decision."""
    inst = _inst(instance_id)
    sql = "SELECT decision_data FROM decisions WHERE instance_id = %s AND date = %s AND ticker = %s AND agent = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str, ticker, agent))
            row = cur.fetchone()
            return row["decision_data"] if row else None


def get_decisions_for_date(date_str: str, instance_id: str | None = None) -> list[dict]:
    """Return all agent decision dicts for a given trading date within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT decision_data FROM decisions WHERE instance_id = %s AND date = %s ORDER BY ticker ASC, agent ASC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            rows = cur.fetchall()
            return [r["decision_data"] for r in rows]


# ─── Trades ─────────────────────────────────────────────────────────────────

def put_trade(item: dict, instance_id: str | None = None) -> None:
    """Insert a simulated trade fill idempotently (persisting reason and instance_id)."""
    settings = get_settings()
    if settings.dry_run:
        return

    inst = _inst(instance_id or item.get("instance_id"))
    trade_id = item.get("trade_id") or item.get("SK", "").removeprefix("TRADE#") or str(datetime.now(IST).timestamp())
    date_val = (
        item.get("date")
        or item.get("trade_date")
        or (item.get("PK", "").removeprefix("DATE#") if "PK" in item else str(date.today()))
    )
    ticker = str(item.get("ticker", "")).upper()
    side = str(item.get("side", item.get("action", "BUY")))
    qty = int(item.get("qty", 0))
    price = float(item.get("price", item.get("fill_price", 0.0)))
    trade_value_inr = float(item.get("trade_value_inr", 0.0))
    cost_inr = float(item.get("cost_inr", item.get("simulated_cost_inr", 0.0)))
    cost_bps = float(item.get("cost_bps", item.get("simulated_cost_bps", 0.0)))
    slippage_bps = float(item.get("slippage_bps", 0.0))
    charges_breakdown = json.dumps(_serialize_for_json(item.get("charges_breakdown", {})))
    reason = str(item.get("reason", "ENTRY"))

    sql = """
    INSERT INTO trades (
        trade_id, instance_id, date, ticker, side, qty, price, trade_value_inr,
        cost_inr, cost_bps, slippage_bps, charges_breakdown, reason, created_at
    ) VALUES (
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, NOW()
    )
    ON CONFLICT (trade_id) DO UPDATE SET
        instance_id = EXCLUDED.instance_id,
        price = EXCLUDED.price,
        trade_value_inr = EXCLUDED.trade_value_inr,
        cost_inr = EXCLUDED.cost_inr,
        cost_bps = EXCLUDED.cost_bps,
        slippage_bps = EXCLUDED.slippage_bps,
        charges_breakdown = EXCLUDED.charges_breakdown,
        reason = EXCLUDED.reason;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    trade_id, inst, date_val, ticker, side, qty, price, trade_value_inr,
                    cost_inr, cost_bps, slippage_bps, charges_breakdown, reason,
                ),
            )
        conn.commit()


def get_trades_for_date(date_str: str, instance_id: str | None = None) -> list[dict]:
    """Return all trades for a given date within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM trades WHERE instance_id = %s AND date = %s ORDER BY created_at ASC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            rows = cur.fetchall()
            return [_serialize_for_json(r) for r in rows]


def get_all_trades(instance_id: str | None = None) -> list[dict]:
    """Return all trades in history within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM trades WHERE instance_id = %s ORDER BY date ASC, created_at ASC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst,))
            rows = cur.fetchall()
            return [_serialize_for_json(r) for r in rows]


# ─── NAV History ────────────────────────────────────────────────────────────

def put_nav(item: dict, instance_id: str | None = None) -> None:
    """Save daily portfolio NAV snapshot."""
    settings = get_settings()
    if settings.dry_run:
        return

    date_val = item.get("date") or (item.get("PK", "").removeprefix("DATE#") if "PK" in item else str(date.today()))
    nav_inr = float(item.get("nav_inr", 0.0))
    cash_inr = float(item.get("cash_inr", 0.0))
    equity_value_inr = float(item.get("equity_value_inr", 0.0))
    daily_return_pct = float(item.get("daily_return_pct", 0.0))
    cumulative_return_pct = float(item.get("cumulative_return_pct", 0.0))
    drawdown_pct = float(item.get("drawdown_pct", 0.0))
    open_positions = int(item.get("open_positions", 0))
    nifty50_close = float(item.get("nifty50_close", 0.0))
    nifty50_daily_return_pct = float(item.get("nifty50_daily_return_pct", 0.0))
    total_llm_cost_usd_today = float(item.get("total_llm_cost_usd_today", 0.0))
    peak_nav_raw = item.get("peak_nav_inr")
    peak_nav_inr = float(peak_nav_raw) if peak_nav_raw is not None and float(peak_nav_raw) > 0 else nav_inr
    inst = _inst(instance_id or item.get("instance_id"))

    sql = """
    INSERT INTO nav_history (
        instance_id, date, nav_inr, cash_inr, equity_value_inr, daily_return_pct,
        cumulative_return_pct, drawdown_pct, open_positions,
        nifty50_close, nifty50_daily_return_pct, total_llm_cost_usd_today, peak_nav_inr, created_at
    ) VALUES (
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW()
    )
    ON CONFLICT (instance_id, date) DO UPDATE SET
        nav_inr = EXCLUDED.nav_inr,
        cash_inr = EXCLUDED.cash_inr,
        equity_value_inr = EXCLUDED.equity_value_inr,
        daily_return_pct = EXCLUDED.daily_return_pct,
        cumulative_return_pct = EXCLUDED.cumulative_return_pct,
        drawdown_pct = EXCLUDED.drawdown_pct,
        open_positions = EXCLUDED.open_positions,
        nifty50_close = EXCLUDED.nifty50_close,
        nifty50_daily_return_pct = EXCLUDED.nifty50_daily_return_pct,
        total_llm_cost_usd_today = EXCLUDED.total_llm_cost_usd_today,
        peak_nav_inr = EXCLUDED.peak_nav_inr,
        created_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst, date_val, nav_inr, cash_inr, equity_value_inr, daily_return_pct,
                    cumulative_return_pct, drawdown_pct, open_positions,
                    nifty50_close, nifty50_daily_return_pct, total_llm_cost_usd_today, peak_nav_inr,
                )
            )
        conn.commit()


def put_portfolio_metrics(item: dict, instance_id: str | None = None) -> None:
    """Persist precomputed portfolio metrics & benchmark series for a run_date."""
    settings = get_settings()
    if settings.dry_run:
        logger.debug("[DRY RUN] put_portfolio_metrics → %s", item.get("run_date"))
        return

    inst = _inst(instance_id or item.get("instance_id"))
    run_date = item.get("run_date") or str(date.today())
    sql = """
    INSERT INTO portfolio_metrics (
        instance_id, run_date, initial_capital_inr, sharpe, sortino, max_drawdown_pct,
        current_drawdown_pct, win_rate, profit_factor, avg_win_loss_ratio,
        total_trades, total_llm_cost_usd, days_running,
        benchmark_comparison, agent_hit_rates, agent_cost_breakdown, created_at
    ) VALUES (
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
        %s::jsonb, %s::jsonb, %s::jsonb, NOW()
    )
    ON CONFLICT (instance_id, run_date) DO UPDATE SET
        initial_capital_inr = EXCLUDED.initial_capital_inr,
        sharpe = EXCLUDED.sharpe,
        sortino = EXCLUDED.sortino,
        max_drawdown_pct = EXCLUDED.max_drawdown_pct,
        current_drawdown_pct = EXCLUDED.current_drawdown_pct,
        win_rate = EXCLUDED.win_rate,
        profit_factor = EXCLUDED.profit_factor,
        avg_win_loss_ratio = EXCLUDED.avg_win_loss_ratio,
        total_trades = EXCLUDED.total_trades,
        total_llm_cost_usd = EXCLUDED.total_llm_cost_usd,
        days_running = EXCLUDED.days_running,
        benchmark_comparison = EXCLUDED.benchmark_comparison,
        agent_hit_rates = EXCLUDED.agent_hit_rates,
        agent_cost_breakdown = EXCLUDED.agent_cost_breakdown,
        created_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    run_date,
                    float(item.get("initial_capital_inr", settings.initial_capital_inr)),
                    float(item.get("sharpe", 0.0)),
                    float(item.get("sortino", 0.0)),
                    float(item.get("max_drawdown_pct", 0.0)),
                    float(item.get("current_drawdown_pct", 0.0)),
                    float(item.get("win_rate", 0.0)),
                    float(item.get("profit_factor", 0.0)),
                    float(item.get("avg_win_loss_ratio", 0.0)),
                    int(item.get("total_trades", 0)),
                    float(item.get("total_llm_cost_usd", 0.0)),
                    int(item.get("days_running", 0)),
                    json.dumps(_serialize_for_json(item.get("benchmark_comparison", {}))),
                    json.dumps(_serialize_for_json(item.get("agent_hit_rates", []))),
                    json.dumps(_serialize_for_json(item.get("agent_cost_breakdown", []))),
                ),
            )
        conn.commit()


def get_nav(date_str: str, instance_id: str | None = None) -> dict | None:
    """Fetch NAV snapshot for an exact date within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM nav_history WHERE instance_id = %s AND date = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def get_latest_nav_before(date_str: str, instance_id: str | None = None) -> dict | None:
    """Fetch the most recent NAV snapshot strictly before `date_str` for an instance."""
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM nav_history
    WHERE instance_id = %s AND date < %s::date
    ORDER BY date DESC
    LIMIT 1;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def get_nav_history(
    from_date: str | None = None,
    to_date: str | None = None,
    instance_id: str | None = None,
) -> list[dict]:
    """Fetch NAV time series scoped by instance_id."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM nav_history WHERE instance_id = %s"
    params: list[Any] = [inst]
    if from_date and to_date:
        sql += " AND date >= %s AND date <= %s"
        params.extend([from_date, to_date])
    elif from_date:
        sql += " AND date >= %s"
        params.append(from_date)
    elif to_date:
        sql += " AND date <= %s"
        params.append(to_date)
    sql += " ORDER BY date ASC;"

    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
            return [_serialize_for_json(r) for r in rows]


def daily_run_already_completed(date_str: str, instance_id: str | None = None) -> bool:
    """Check if the daily run for date_str is already completed for this instance."""
    nav = get_nav(date_str, instance_id=instance_id)
    return nav is not None


# ─── Daily Reports ──────────────────────────────────────────────────────────

def save_daily_report(report: dict, instance_id: str | None = None) -> None:
    """Persist daily report to daily_reports table."""
    settings = get_settings()
    if settings.dry_run:
        logger.info("[DRY RUN] save_daily_report for %s", report.get("run_date"))
        return

    inst = _inst(instance_id or report.get("instance_id"))
    run_date = report.get("run_date")
    started_at = report.get("started_at")
    completed_at = report.get("completed_at")
    duration_s = float(report.get("duration_seconds", 0.0))
    macro = json.dumps(_serialize_for_json(report.get("macro", {})))
    summary = json.dumps(_serialize_for_json(report.get("summary", {})))
    run_errors = json.dumps(_serialize_for_json(report.get("run_errors", [])))
    tickers = json.dumps(_serialize_for_json(report.get("tickers", [])))

    sql = """
    INSERT INTO daily_reports (
        instance_id, run_date, started_at, completed_at, duration_seconds,
        macro, summary, run_errors, tickers, created_at
    ) VALUES (
        %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, NOW()
    )
    ON CONFLICT (instance_id, run_date) DO UPDATE SET
        started_at = EXCLUDED.started_at,
        completed_at = EXCLUDED.completed_at,
        duration_seconds = EXCLUDED.duration_seconds,
        macro = EXCLUDED.macro,
        summary = EXCLUDED.summary,
        run_errors = EXCLUDED.run_errors,
        tickers = EXCLUDED.tickers,
        created_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, run_date, started_at, completed_at, duration_s, macro, summary, run_errors, tickers))
        conn.commit()
    logger.info("Daily report persisted to PostgreSQL for %s", run_date)


def get_daily_report(date_str: str, instance_id: str | None = None) -> dict | None:
    """Fetch daily report for date string within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT * FROM daily_reports WHERE instance_id = %s AND run_date = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            row = cur.fetchone()
            if not row:
                return None
            return {
                "run_date": str(row["run_date"]),
                "started_at": row["started_at"].isoformat() if row["started_at"] else None,
                "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
                "duration_seconds": float(row["duration_seconds"] or 0),
                "macro": row["macro"] or {},
                "summary": row["summary"] or {},
                "run_errors": row["run_errors"] or [],
                "tickers": row["tickers"] or [],
            }


# ─── Daily Logs ─────────────────────────────────────────────────────────────

def save_daily_log(
    run_datetime: str,
    date_str: str,
    lines: list[dict],
    error_count: int = 0,
    warning_count: int = 0,
    instance_id: str | None = None,
) -> None:
    """Save parsed log lines for a run session."""
    settings = get_settings()
    if settings.dry_run:
        return

    inst = _inst(instance_id)
    sql = """
    INSERT INTO daily_logs (
        instance_id, run_datetime, date, lines, total_lines, error_count, warning_count, created_at
    ) VALUES (
        %s, %s, %s, %s::jsonb, %s, %s, %s, NOW()
    )
    ON CONFLICT (instance_id, run_datetime) DO UPDATE SET
        lines = EXCLUDED.lines,
        total_lines = EXCLUDED.total_lines,
        error_count = EXCLUDED.error_count,
        warning_count = EXCLUDED.warning_count;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (inst, run_datetime, date_str, json.dumps(_serialize_for_json(lines)), len(lines), error_count, warning_count)
            )
        conn.commit()


def get_daily_logs(date_str: str, instance_id: str | None = None) -> list[dict]:
    """Fetch log lines for a date within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT lines FROM daily_logs WHERE instance_id = %s AND date = %s ORDER BY created_at DESC LIMIT 1;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            row = cur.fetchone()
            return row["lines"] if row else []


def list_log_sessions(date_str: str, instance_id: str | None = None) -> list[dict]:
    """List all log sessions for a date within an instance."""
    inst = _inst(instance_id)
    sql = "SELECT run_datetime, total_lines, error_count, warning_count, created_at FROM daily_logs WHERE instance_id = %s AND date = %s ORDER BY created_at DESC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            rows = cur.fetchall()
            return [
                {
                    "key": f"logs/{date_str}/run-{r['run_datetime']}.log",
                    "run_datetime": r["run_datetime"],
                    "line_count": r["total_lines"],
                    "error_count": r["error_count"],
                    "warning_count": r["warning_count"],
                    "has_error": r["error_count"] > 0,
                    "last_modified": r["created_at"].isoformat() if r["created_at"] else "",
                }
                for r in rows
            ]


# ─── Autopilot v1 Tables (Profile, Watchlist, Research, Gate, Orders, Alerts, Review) ───

def _inst(instance_id: str | None = None) -> str:
    return instance_id or get_settings().instance_id


def get_profile(instance_id: str | None = None) -> dict | None:
    sql = "SELECT * FROM profile WHERE instance_id = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (_inst(instance_id),))
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def upsert_profile(data: dict, instance_id: str | None = None) -> dict:
    inst = _inst(instance_id)
    settings = get_settings()
    if settings.dry_run:
        return {**data, "instance_id": inst}
    sql = """
    INSERT INTO profile (
        instance_id, horizon, risk_pct, max_positions, capital_inr,
        autopilot_enabled, slack_enabled, updated_at
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
    ON CONFLICT (instance_id) DO UPDATE SET
        horizon = EXCLUDED.horizon,
        risk_pct = EXCLUDED.risk_pct,
        max_positions = EXCLUDED.max_positions,
        capital_inr = EXCLUDED.capital_inr,
        autopilot_enabled = EXCLUDED.autopilot_enabled,
        slack_enabled = EXCLUDED.slack_enabled,
        updated_at = NOW()
    RETURNING *;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    data.get("horizon", "swing"),
                    float(data.get("risk_pct", 0.01)),
                    int(data.get("max_positions", 5)),
                    float(data.get("capital_inr", 1_000_000.0)),
                    bool(data.get("autopilot_enabled", True)),
                    bool(data.get("slack_enabled", False)),
                ),
            )
            row = cur.fetchone()
        conn.commit()
    return _serialize_for_json(row)


def set_autopilot_enabled(enabled: bool, instance_id: str | None = None) -> dict:
    inst = _inst(instance_id)
    sql = """
    INSERT INTO profile (instance_id, autopilot_enabled, updated_at)
    VALUES (%s, %s, NOW())
    ON CONFLICT (instance_id) DO UPDATE SET
        autopilot_enabled = EXCLUDED.autopilot_enabled,
        updated_at = NOW()
    RETURNING *;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, bool(enabled)))
            row = cur.fetchone()
        conn.commit()
    return _serialize_for_json(row)


def put_watchlist_entry(item: dict, instance_id: str | None = None) -> None:
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO watchlist_entries (
        instance_id, date, symbol, name, sector, trigger, watch_out,
        already_ran, score, label, status, skip_reasons, sources
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
    ON CONFLICT (instance_id, date, symbol) DO UPDATE SET
        name = EXCLUDED.name,
        sector = EXCLUDED.sector,
        trigger = EXCLUDED.trigger,
        watch_out = EXCLUDED.watch_out,
        already_ran = EXCLUDED.already_ran,
        score = EXCLUDED.score,
        label = EXCLUDED.label,
        status = EXCLUDED.status,
        skip_reasons = EXCLUDED.skip_reasons,
        sources = EXCLUDED.sources;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    item["date"],
                    item["symbol"].upper(),
                    item.get("name", ""),
                    item.get("sector", ""),
                    item.get("trigger", ""),
                    item.get("watch_out", ""),
                    bool(item.get("already_ran", False)),
                    float(item.get("score", 0.0)),
                    item.get("label", "Avoid for now"),
                    item.get("status", "SKIPPED"),
                    json.dumps(_serialize_for_json(item.get("skip_reasons", []))),
                    json.dumps(_serialize_for_json(item.get("sources", []))),
                ),
            )
        conn.commit()


def get_watchlist(date_str: str | None = None, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if date_str:
                cur.execute(
                    "SELECT * FROM watchlist_entries WHERE instance_id = %s AND date = %s ORDER BY score DESC, symbol ASC;",
                    (inst, date_str),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM watchlist_entries
                    WHERE instance_id = %s AND date = (
                        SELECT MAX(date) FROM watchlist_entries WHERE instance_id = %s
                    )
                    ORDER BY score DESC, symbol ASC;
                    """,
                    (inst, inst),
                )
            rows = cur.fetchall()
            return [_serialize_for_json(r) for r in rows]


def put_research_report(item: dict, instance_id: str | None = None) -> None:
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO research_reports (
        instance_id, date, symbol, thesis, risks, scores, levels, sources, raw_agents
    ) VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
    ON CONFLICT (instance_id, date, symbol) DO UPDATE SET
        thesis = EXCLUDED.thesis,
        risks = EXCLUDED.risks,
        scores = EXCLUDED.scores,
        levels = EXCLUDED.levels,
        sources = EXCLUDED.sources,
        raw_agents = EXCLUDED.raw_agents;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    item["date"],
                    item["symbol"].upper(),
                    json.dumps(_serialize_for_json(item.get("thesis", []))),
                    json.dumps(_serialize_for_json(item.get("risks", []))),
                    json.dumps(_serialize_for_json(item.get("scores", {}))),
                    json.dumps(_serialize_for_json(item.get("levels", {}))),
                    json.dumps(_serialize_for_json(item.get("sources", []))),
                    json.dumps(_serialize_for_json(item.get("raw_agents", {}))),
                ),
            )
        conn.commit()


def get_research_report(symbol: str, date_str: str | None = None, instance_id: str | None = None) -> dict | None:
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if date_str:
                cur.execute(
                    "SELECT * FROM research_reports WHERE instance_id = %s AND symbol = %s AND date = %s;",
                    (inst, symbol.upper(), date_str),
                )
            else:
                cur.execute(
                    "SELECT * FROM research_reports WHERE instance_id = %s AND symbol = %s ORDER BY date DESC LIMIT 1;",
                    (inst, symbol.upper()),
                )
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def put_gate_result(item: dict, instance_id: str | None = None) -> None:
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO gate_results (
        instance_id, date, symbol, rules, outcome, failing_rules,
        levels, structured_rules, rule_causes
    ) VALUES (%s, %s, %s, %s::jsonb, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
    ON CONFLICT (instance_id, date, symbol) DO UPDATE SET
        rules = EXCLUDED.rules,
        outcome = EXCLUDED.outcome,
        failing_rules = EXCLUDED.failing_rules,
        levels = EXCLUDED.levels,
        structured_rules = EXCLUDED.structured_rules,
        rule_causes = EXCLUDED.rule_causes;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    item["date"],
                    item["symbol"].upper(),
                    json.dumps(_serialize_for_json(item.get("rules", []))),
                    item.get("outcome", "SKIPPED"),
                    json.dumps(_serialize_for_json(item.get("failing_rules", []))),
                    json.dumps(_serialize_for_json(item.get("levels", {}))),
                    json.dumps(_serialize_for_json(item.get("structured_rules", []))),
                    json.dumps(_serialize_for_json(item.get("rule_causes", {}))),
                ),
            )
        conn.commit()


def get_gate_result(symbol: str, date_str: str | None = None, instance_id: str | None = None) -> dict | None:
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if date_str:
                cur.execute(
                    "SELECT * FROM gate_results WHERE instance_id = %s AND symbol = %s AND date = %s;",
                    (inst, symbol.upper(), date_str),
                )
            else:
                cur.execute(
                    "SELECT * FROM gate_results WHERE instance_id = %s AND symbol = %s ORDER BY date DESC LIMIT 1;",
                    (inst, symbol.upper()),
                )
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def get_gate_results_since(
    start_date: str,
    end_date: str | None = None,
    instance_id: str | None = None,
) -> list[dict]:
    """Fetch all gate_results rows for `instance_id` within [start_date, end_date]."""
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if end_date:
                cur.execute(
                    """
                    SELECT * FROM gate_results
                    WHERE instance_id = %s AND date >= %s::date AND date <= %s::date
                    ORDER BY date ASC, symbol ASC;
                    """,
                    (inst, start_date, end_date),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM gate_results
                    WHERE instance_id = %s AND date >= %s::date
                    ORDER BY date ASC, symbol ASC;
                    """,
                    (inst, start_date),
                )
            return [_serialize_for_json(r) for r in cur.fetchall()]


def put_pending_order(order: dict, instance_id: str | None = None) -> None:
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO pending_orders (
        instance_id, created_date, symbol, qty, entry_low, entry_high, stop,
        target1, target2, horizon_days, sector, kill_conditions, thesis_summary, score, status
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
    ON CONFLICT (instance_id, created_date, symbol) DO UPDATE SET
        qty = EXCLUDED.qty,
        entry_low = EXCLUDED.entry_low,
        entry_high = EXCLUDED.entry_high,
        stop = EXCLUDED.stop,
        target1 = EXCLUDED.target1,
        target2 = EXCLUDED.target2,
        horizon_days = EXCLUDED.horizon_days,
        sector = EXCLUDED.sector,
        kill_conditions = EXCLUDED.kill_conditions,
        thesis_summary = EXCLUDED.thesis_summary,
        score = EXCLUDED.score,
        status = EXCLUDED.status,
        updated_at = NOW()
    WHERE pending_orders.status = 'QUEUED';
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    order["created_date"],
                    order["symbol"].upper(),
                    int(order["qty"]),
                    float(order["entry_low"]),
                    float(order["entry_high"]),
                    float(order["stop"]),
                    float(order["target1"]),
                    float(order.get("target2", 0.0)),
                    int(order.get("horizon_days", 5)),
                    order.get("sector", ""),
                    json.dumps(_serialize_for_json(order.get("kill_conditions", []))),
                    order.get("thesis_summary", ""),
                    float(order.get("score", 0.0)),
                    order.get("status", "QUEUED"),
                ),
            )
        conn.commit()


def get_pending_orders(status: str = "QUEUED", instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM pending_orders WHERE instance_id = %s AND status = %s ORDER BY created_date DESC, score DESC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, status))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def update_pending_order_status(
    order_id: int,
    status: str,
    expiry_reason: str | None = None,
    filled_date: str | None = None,
    filled_price: float | None = None,
) -> dict | None:
    """Guarded order transition: only updates rows currently in QUEUED state."""
    if get_settings().dry_run:
        return {"id": order_id, "status": status}
    sql = """
    UPDATE pending_orders
    SET status = %s, expiry_reason = %s, filled_date = %s, filled_price = %s, updated_at = NOW()
    WHERE id = %s AND status = 'QUEUED'
    RETURNING *;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (status, expiry_reason, filled_date, filled_price, order_id))
            row = cur.fetchone()
        conn.commit()
    return _serialize_for_json(row) if row else None


def cancel_queued_orders(
    reason: str = "CANCELLED · autopilot disabled",
    instance_id: str | None = None,
) -> list[dict]:
    """Cancel all currently QUEUED pending_orders for an instance."""
    if get_settings().dry_run:
        return []
    inst = _inst(instance_id)
    sql = """
    UPDATE pending_orders
    SET status = 'CANCELLED', expiry_reason = %s, updated_at = NOW()
    WHERE instance_id = %s AND status = 'QUEUED'
    RETURNING *;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (reason, inst))
            rows = cur.fetchall()
        conn.commit()
    return [_serialize_for_json(r) for r in rows]


def insert_alert(
    *,
    kind: str,
    severity: str,
    dedupe_key: str,
    payload: dict,
    delivered: bool = False,
    error: str | None = None,
    instance_id: str | None = None,
) -> bool:
    """Insert alert if dedupe_key is new. Returns True if inserted, False if duplicate."""
    if get_settings().dry_run:
        return True
    inst = _inst(instance_id)
    sql = """
    INSERT INTO alerts (instance_id, kind, severity, dedupe_key, payload, delivered, error)
    VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s)
    ON CONFLICT (dedupe_key) DO NOTHING
    RETURNING id;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, kind, severity, dedupe_key, json.dumps(_serialize_for_json(payload)), delivered, error))
            row = cur.fetchone()
        conn.commit()
    return row is not None


def update_alert_delivery(dedupe_key: str, delivered: bool, error: str | None = None) -> None:
    if get_settings().dry_run:
        return
    sql = "UPDATE alerts SET delivered = %s, error = %s WHERE dedupe_key = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (delivered, error, dedupe_key))
        conn.commit()


def get_recent_alerts(limit: int = 10, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM alerts WHERE instance_id = %s ORDER BY created_at DESC LIMIT %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, limit))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_closed_positions(instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM positions WHERE instance_id = %s AND is_closed = TRUE ORDER BY exit_date DESC NULLS LAST;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst,))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def insert_lesson(
    week_start: str,
    text: str,
    supporting_stats: dict,
    instance_id: str | None = None,
    lesson_hash: str | None = None,
) -> None:
    if get_settings().dry_run:
        return
    import hashlib

    inst = _inst(instance_id)
    computed_hash = lesson_hash or hashlib.sha256(f"{week_start}:{text.strip()}".encode("utf-8")).hexdigest()[:32]
    sql = """
    INSERT INTO lessons (instance_id, week_start, text, supporting_stats, lesson_hash, updated_at)
    VALUES (%s, %s, %s, %s::jsonb, %s, NOW())
    ON CONFLICT (instance_id, week_start, lesson_hash) WHERE lesson_hash IS NOT NULL
    DO UPDATE SET
        text = EXCLUDED.text,
        supporting_stats = EXCLUDED.supporting_stats,
        updated_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (inst, week_start, text, json.dumps(_serialize_for_json(supporting_stats)), computed_hash),
            )
        conn.commit()


def get_lessons(limit: int = 10, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM lessons WHERE instance_id = %s ORDER BY week_start DESC, created_at DESC LIMIT %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, limit))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_lessons_for_week(week_start: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM lessons WHERE instance_id = %s AND week_start = %s::date ORDER BY id ASC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, week_start))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def insert_rule_proposal(
    key: str,
    current_value: str,
    proposed_value: str,
    rationale: str,
    instance_id: str | None = None,
    week_start: str | None = None,
    proposal_hash: str | None = None,
    evidence: dict | None = None,
) -> None:
    if get_settings().dry_run:
        return
    import hashlib

    inst = _inst(instance_id)
    ev_json = json.dumps(_serialize_for_json(evidence or {}))
    if week_start:
        computed_hash = proposal_hash or hashlib.sha256(
            f"{week_start}:{key}:{current_value}:{proposed_value}".encode("utf-8")
        ).hexdigest()[:32]
        sql = """
        INSERT INTO rule_proposals (
            instance_id, week_start, proposal_hash, key, current_value,
            proposed_value, rationale, evidence, updated_at
        ) VALUES (%s, %s::date, %s, %s, %s, %s, %s, %s::jsonb, NOW())
        ON CONFLICT (instance_id, week_start, proposal_hash)
            WHERE week_start IS NOT NULL AND proposal_hash IS NOT NULL
        DO UPDATE SET
            rationale = EXCLUDED.rationale,
            evidence = EXCLUDED.evidence,
            updated_at = NOW();
        """
        params = (inst, week_start, computed_hash, key, str(current_value), str(proposed_value), rationale, ev_json)
    else:
        sql = """
        INSERT INTO rule_proposals (
            instance_id, key, current_value, proposed_value, rationale, evidence
        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb);
        """
        params = (inst, key, str(current_value), str(proposed_value), rationale, ev_json)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()


def get_rule_proposals(instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = "SELECT * FROM rule_proposals WHERE instance_id = %s ORDER BY created_at DESC;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst,))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def decide_rule_proposal(proposal_id: int, decision: str, instance_id: str | None = None) -> dict | None:
    """Approve or reject a rule proposal. Only whitelisted keys write to rule_overrides."""
    from trader.config.rules import WHITELISTED_OVERRIDE_KEYS

    inst = _inst(instance_id)
    status = "APPROVED" if decision.upper() == "APPROVE" else "REJECTED"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE rule_proposals
                SET status = %s, decided_at = NOW()
                WHERE id = %s AND instance_id = %s
                RETURNING *;
                """,
                (status, proposal_id, inst),
            )
            row = cur.fetchone()
            if not row:
                return None
            if status == "APPROVED":
                if row["key"] not in WHITELISTED_OVERRIDE_KEYS:
                    raise ValueError(f"Key '{row['key']}' is not whitelisted for rule overrides.")
                cur.execute(
                    """
                    INSERT INTO rule_overrides (instance_id, key, value, approved_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (instance_id, key) DO UPDATE SET
                        value = EXCLUDED.value,
                        approved_at = NOW();
                    """,
                    (inst, row["key"], row["proposed_value"]),
                )
        conn.commit()
    return _serialize_for_json(row)


def get_rule_overrides(instance_id: str | None = None) -> dict[str, str]:
    inst = _inst(instance_id)
    sql = "SELECT key, value FROM rule_overrides WHERE instance_id = %s;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst,))
            return {r["key"]: r["value"] for r in cur.fetchall()}


# ─── Wallet Transactions ──────────────────────────────────────────────────────

def put_wallet_transaction(tx: dict, instance_id: str | None = None) -> None:
    """Persist a wallet DEBIT/CREDIT transaction for audit and multi-tenant isolation."""
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO wallet_transactions (
        tx_id, instance_id, side, amount_inr, balance_after_inr, reference, metadata
    ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
    ON CONFLICT (tx_id) DO NOTHING;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    tx["tx_id"],
                    inst,
                    tx["side"],
                    float(tx["amount_inr"]),
                    float(tx["balance_after_inr"]),
                    tx["reference"],
                    json.dumps(_serialize_for_json(tx.get("metadata", {}))),
                ),
            )
        conn.commit()


def get_wallet_transactions(limit: int = 50, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT tx_id, instance_id, side, amount_inr, balance_after_inr, reference, metadata, created_at
    FROM wallet_transactions
    WHERE instance_id = %s
    ORDER BY created_at DESC
    LIMIT %s;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, limit))
            return [_serialize_for_json(r) for r in cur.fetchall()]


# ─── Bhavcopy Market Bars ─────────────────────────────────────────────────────

def upsert_bhavcopy_bars(
    trade_date_str: str,
    rows: list[dict],
    *,
    file_sha256: str = "",
    universe_count: int = 0,
    source: str = "nse_bhavcopy",
    chunk_size: int = 250,
) -> int:
    """Persist NSE Bhavcopy EOD bars keyed by (trade_date, symbol, series)."""
    if get_settings().dry_run or not rows:
        return 0
    row_placeholder = "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    sql_prefix = """
    INSERT INTO bhavcopy_bars (
        trade_date, symbol, series, isin, prev_close, open, high, low, close,
        last_price, avg_price, volume, turnover_lacs, deliv_qty, deliv_pct, file_sha256
    ) VALUES
    """
    sql_suffix = """
    ON CONFLICT (trade_date, symbol, series) DO UPDATE SET
        isin = EXCLUDED.isin,
        prev_close = EXCLUDED.prev_close,
        open = EXCLUDED.open,
        high = EXCLUDED.high,
        low = EXCLUDED.low,
        close = EXCLUDED.close,
        last_price = EXCLUDED.last_price,
        avg_price = EXCLUDED.avg_price,
        volume = EXCLUDED.volume,
        turnover_lacs = EXCLUDED.turnover_lacs,
        deliv_qty = EXCLUDED.deliv_qty,
        deliv_pct = EXCLUDED.deliv_pct,
        file_sha256 = EXCLUDED.file_sha256,
        ingested_at = NOW();
    """
    log_sql = """
    INSERT INTO bhavcopy_ingest_log (
        trade_date, file_sha256, row_count, universe_count, source
    ) VALUES (%s, %s, %s, %s, %s)
    ON CONFLICT (trade_date) DO UPDATE SET
        file_sha256 = EXCLUDED.file_sha256,
        row_count = EXCLUDED.row_count,
        universe_count = EXCLUDED.universe_count,
        source = EXCLUDED.source,
        ingested_at = NOW();
    """
    params = [
        (
            r.get("trade_date", trade_date_str),
            str(r["symbol"]).upper(),
            str(r.get("series", "EQ")).upper(),
            str(r.get("isin", "")).upper(),
            r.get("prev_close"),
            float(r["open"]),
            float(r["high"]),
            float(r["low"]),
            float(r["close"]),
            r.get("last_price"),
            r.get("avg_price"),
            int(r.get("volume", 0)),
            r.get("turnover_lacs"),
            r.get("deliv_qty"),
            r.get("deliv_pct"),
            file_sha256,
        )
        for r in rows
    ]
    with _get_connection() as conn:
        with conn.cursor() as cur:
            for start in range(0, len(params), chunk_size):
                chunk = params[start : start + chunk_size]
                placeholders = ", ".join([row_placeholder] * len(chunk))
                flat = [val for tup in chunk for val in tup]
                cur.execute(f"{sql_prefix} {placeholders} {sql_suffix}", flat, prepare=False)
            cur.execute(log_sql, (trade_date_str, file_sha256, len(params), universe_count, source), prepare=False)
        conn.commit()
    return len(params)


def get_bhavcopy_distinct_dates(up_to_date: str, limit: int = 300) -> list[str]:
    """Return up to `limit` distinct trading dates present in bhavcopy_bars <= `up_to_date`, chronological."""
    sql = """
    SELECT DISTINCT trade_date::text AS td
    FROM bhavcopy_bars
    WHERE trade_date <= %s::date
    ORDER BY td DESC
    LIMIT %s;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (up_to_date, limit))
            dates = [str(r["td"])[:10] for r in cur.fetchall()]
    dates.reverse()
    return dates


def get_bhavcopy_ingest_info(trade_date_str: str) -> dict | None:
    """Return bhavcopy_ingest_log row for `trade_date_str` if ingested."""
    sql = "SELECT * FROM bhavcopy_ingest_log WHERE trade_date = %s::date LIMIT 1;"
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (trade_date_str,))
            row = cur.fetchone()
    return _serialize_for_json(row) if row else None


def get_bhavcopy_bars_for_dates(
    dates: list[str],
    symbols: list[str] | None = None,
) -> list[dict]:
    """Load EQ/BE Bhavcopy bars for the given list of trade_date strings."""
    if not dates:
        return []
    if symbols:
        sql = """
        SELECT trade_date::text AS trade_date, symbol, series, isin,
               prev_close, open, high, low, close, volume, deliv_qty, deliv_pct
        FROM bhavcopy_bars
        WHERE trade_date = ANY(%s::date[])
          AND symbol = ANY(%s::text[])
          AND series IN ('EQ', 'BE')
        ORDER BY symbol ASC, trade_date ASC, (series = 'EQ') DESC;
        """
        args: tuple = (dates, [s.upper() for s in symbols])
    else:
        sql = """
        SELECT trade_date::text AS trade_date, symbol, series, isin,
               prev_close, open, high, low, close, volume, deliv_qty, deliv_pct
        FROM bhavcopy_bars
        WHERE trade_date = ANY(%s::date[])
          AND series IN ('EQ', 'BE')
        ORDER BY symbol ASC, trade_date ASC, (series = 'EQ') DESC;
        """
        args = (dates,)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_bhavcopy_symbol_bars(symbol: str, up_to_date: str, limit: int = 300) -> list[dict]:
    """Load up to `limit` chronological EQ/BE Bhavcopy bars for `symbol` <= `up_to_date`."""
    sql = """
    SELECT trade_date::text AS trade_date, symbol, series, isin,
           prev_close, open, high, low, close, volume, deliv_qty, deliv_pct
    FROM bhavcopy_bars
    WHERE symbol = %s
      AND trade_date <= %s::date
      AND series IN ('EQ', 'BE')
    ORDER BY trade_date DESC, (series = 'EQ') DESC
    LIMIT %s;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (symbol.upper(), up_to_date, limit))
            rows = [_serialize_for_json(r) for r in cur.fetchall()]
    rows.reverse()
    return rows


# ─── Gate Evaluations & Run Context (006) ────────────────────────────────────

def put_gate_evaluations(rows: list[dict], instance_id: str | None = None) -> int:
    """Upsert per-(instance_id, date, symbol, gate_id) diagnostic records."""
    if get_settings().dry_run or not rows:
        return 0
    inst = _inst(instance_id)
    sql = """
    INSERT INTO gate_evaluations (
        instance_id, date, symbol, gate_id, gate_name, status,
        observed, threshold, inputs, reason, value, threshold_num, cause
    ) VALUES (
        %s, %s::date, %s, %s, %s, %s,
        %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s
    )
    ON CONFLICT (instance_id, date, symbol, gate_id) DO UPDATE SET
        gate_name = EXCLUDED.gate_name,
        status = EXCLUDED.status,
        observed = EXCLUDED.observed,
        threshold = EXCLUDED.threshold,
        inputs = EXCLUDED.inputs,
        reason = EXCLUDED.reason,
        value = EXCLUDED.value,
        threshold_num = EXCLUDED.threshold_num,
        cause = EXCLUDED.cause,
        created_at = NOW();
    """
    params = [
        (
            inst,
            r["date"],
            str(r["symbol"]).upper(),
            str(r["gate_id"]),
            str(r.get("gate_name", "")),
            str(r.get("status", "FAIL")),
            json.dumps(_serialize_for_json(r.get("observed", {}))),
            json.dumps(_serialize_for_json(r.get("threshold", {}))),
            json.dumps(_serialize_for_json(r.get("inputs", {}))),
            str(r.get("reason", "")),
            r.get("value"),
            r.get("threshold_num"),
            r.get("cause"),
        )
        for r in rows
    ]
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, params)
        conn.commit()
    return len(params)


def get_gate_evaluations(
    date_str: str,
    symbol: str | None = None,
    instance_id: str | None = None,
) -> list[dict]:
    """Fetch per-gate diagnostic evaluations for `date_str` (and optional `symbol`)."""
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if symbol:
                cur.execute(
                    """
                    SELECT * FROM gate_evaluations
                    WHERE instance_id = %s AND date = %s::date AND symbol = %s
                    ORDER BY gate_id ASC;
                    """,
                    (inst, date_str, symbol.upper()),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM gate_evaluations
                    WHERE instance_id = %s AND date = %s::date
                    ORDER BY symbol ASC, gate_id ASC;
                    """,
                    (inst, date_str),
                )
            return [_serialize_for_json(r) for r in cur.fetchall()]


def put_run_context(item: dict, instance_id: str | None = None) -> None:
    """Upsert per-(instance_id, date) run context, effective rules, and funnel counts."""
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO run_context (
        instance_id, date, git_sha, agent_models, effective_rules, funnel
    ) VALUES (
        %s, %s::date, %s, %s::jsonb, %s::jsonb, %s::jsonb
    )
    ON CONFLICT (instance_id, date) DO UPDATE SET
        git_sha = EXCLUDED.git_sha,
        agent_models = EXCLUDED.agent_models,
        effective_rules = EXCLUDED.effective_rules,
        funnel = EXCLUDED.funnel,
        updated_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    item["date"],
                    str(item.get("git_sha", "")),
                    json.dumps(_serialize_for_json(item.get("agent_models", {}))),
                    json.dumps(_serialize_for_json(item.get("effective_rules", {}))),
                    json.dumps(_serialize_for_json(item.get("funnel", {}))),
                ),
            )
        conn.commit()


def get_run_context(date_str: str, instance_id: str | None = None) -> dict | None:
    """Fetch persisted run_context row for `date_str`."""
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM run_context WHERE instance_id = %s AND date = %s::date;",
                (inst, date_str),
            )
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


# ─── Weekly Review Diagnostics (007) ─────────────────────────────────────────

def put_run_funnel(item: dict, instance_id: str | None = None) -> None:
    """Upsert one run_funnel row keyed by (instance_id, run_date)."""
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO run_funnel (
        instance_id, run_date, universe_symbols_with_bars, bars_coverage_pct,
        bhavcopy_source, scan_candidates, scan_trigger_breakdown,
        researched, research_failed, skipped_budget,
        pm_buy, pm_hold, pm_other, llm_fallback_count,
        gate_evaluated, gate_passed, queued,
        orders_filled, orders_expired, exits_by_reason,
        llm_cost_usd, duration_seconds, data_flags,
        screen_mode, universe_total, eligible_count, setup_qualified_count,
        passed_g6_count, passed_g7_count, passed_external_count, selected_count,
        updated_at
    ) VALUES (
        %s, %s::date, %s, %s,
        %s, %s, %s::jsonb,
        %s, %s, %s,
        %s, %s, %s, %s,
        %s, %s, %s,
        %s, %s, %s::jsonb,
        %s, %s, %s::jsonb,
        %s, %s, %s, %s,
        %s, %s, %s, %s,
        NOW()
    )
    ON CONFLICT (instance_id, run_date) DO UPDATE SET
        universe_symbols_with_bars = EXCLUDED.universe_symbols_with_bars,
        bars_coverage_pct = EXCLUDED.bars_coverage_pct,
        bhavcopy_source = EXCLUDED.bhavcopy_source,
        scan_candidates = EXCLUDED.scan_candidates,
        scan_trigger_breakdown = EXCLUDED.scan_trigger_breakdown,
        researched = EXCLUDED.researched,
        research_failed = EXCLUDED.research_failed,
        skipped_budget = EXCLUDED.skipped_budget,
        pm_buy = EXCLUDED.pm_buy,
        pm_hold = EXCLUDED.pm_hold,
        pm_other = EXCLUDED.pm_other,
        llm_fallback_count = EXCLUDED.llm_fallback_count,
        gate_evaluated = EXCLUDED.gate_evaluated,
        gate_passed = EXCLUDED.gate_passed,
        queued = EXCLUDED.queued,
        orders_filled = EXCLUDED.orders_filled,
        orders_expired = EXCLUDED.orders_expired,
        exits_by_reason = EXCLUDED.exits_by_reason,
        llm_cost_usd = EXCLUDED.llm_cost_usd,
        duration_seconds = EXCLUDED.duration_seconds,
        data_flags = EXCLUDED.data_flags,
        screen_mode = EXCLUDED.screen_mode,
        universe_total = EXCLUDED.universe_total,
        eligible_count = EXCLUDED.eligible_count,
        setup_qualified_count = EXCLUDED.setup_qualified_count,
        passed_g6_count = EXCLUDED.passed_g6_count,
        passed_g7_count = EXCLUDED.passed_g7_count,
        passed_external_count = EXCLUDED.passed_external_count,
        selected_count = EXCLUDED.selected_count,
        updated_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    item["run_date"],
                    item.get("universe_symbols_with_bars"),
                    item.get("bars_coverage_pct"),
                    item.get("bhavcopy_source"),
                    item.get("scan_candidates"),
                    json.dumps(_serialize_for_json(item.get("scan_trigger_breakdown", {}))),
                    item.get("researched"),
                    item.get("research_failed"),
                    item.get("skipped_budget"),
                    item.get("pm_buy"),
                    item.get("pm_hold"),
                    item.get("pm_other"),
                    item.get("llm_fallback_count"),
                    item.get("gate_evaluated"),
                    item.get("gate_passed"),
                    item.get("queued"),
                    item.get("orders_filled"),
                    item.get("orders_expired"),
                    json.dumps(_serialize_for_json(item.get("exits_by_reason", {}))),
                    item.get("llm_cost_usd"),
                    item.get("duration_seconds"),
                    json.dumps(_serialize_for_json(item.get("data_flags", {}))),
                    item.get("screen_mode"),
                    item.get("universe_total"),
                    item.get("eligible_count"),
                    item.get("setup_qualified_count"),
                    item.get("passed_g6_count"),
                    item.get("passed_g7_count"),
                    item.get("passed_external_count"),
                    item.get("selected_count"),
                ),
            )
        conn.commit()


def get_run_funnel_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM run_funnel
    WHERE instance_id = %s AND run_date >= %s::date AND run_date <= %s::date
    ORDER BY run_date ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_gate_evaluations_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM gate_evaluations
    WHERE instance_id = %s AND date >= %s::date AND date <= %s::date
    ORDER BY date ASC, symbol ASC, gate_id ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_research_reports_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM research_reports
    WHERE instance_id = %s AND date >= %s::date AND date <= %s::date
    ORDER BY date ASC, symbol ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_watchlist_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM watchlist_entries
    WHERE instance_id = %s AND date >= %s::date AND date <= %s::date
    ORDER BY date ASC, score DESC, symbol ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_pending_orders_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM pending_orders
    WHERE instance_id = %s AND created_date >= %s::date AND created_date <= %s::date
    ORDER BY created_date ASC, symbol ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_alerts_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM alerts
    WHERE instance_id = %s
      AND created_at >= %s::date
      AND created_at < (%s::date + INTERVAL '1 day')
    ORDER BY created_at ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_daily_reports_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT run_date, started_at, completed_at, duration_seconds, macro, summary, run_errors
    FROM daily_reports
    WHERE instance_id = %s AND run_date >= %s::date AND run_date <= %s::date
    ORDER BY run_date ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_run_contexts_range(start_date: str, end_date: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM run_context
    WHERE instance_id = %s AND date >= %s::date AND date <= %s::date
    ORDER BY date ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_bhavcopy_ingest_logs_range(start_date: str, end_date: str) -> list[dict]:
    sql = """
    SELECT * FROM bhavcopy_ingest_log
    WHERE trade_date >= %s::date AND trade_date <= %s::date
    ORDER BY trade_date ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_bhavcopy_bars_after_date(
    symbols: list[str],
    start_date: str,
    end_date: str | None = None,
) -> list[dict]:
    if not symbols:
        return []
    syms = [s.upper() for s in symbols]
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if end_date:
                cur.execute(
                    """
                    SELECT trade_date::text AS date, symbol, series, open, high, low, close, volume, deliv_pct
                    FROM bhavcopy_bars
                    WHERE symbol = ANY(%s::text[])
                      AND trade_date > %s::date
                      AND trade_date <= %s::date
                      AND series IN ('EQ', 'BE')
                    ORDER BY symbol ASC, trade_date ASC, (series = 'EQ') DESC;
                    """,
                    (syms, start_date, end_date),
                )
            else:
                cur.execute(
                    """
                    SELECT trade_date::text AS date, symbol, series, open, high, low, close, volume, deliv_pct
                    FROM bhavcopy_bars
                    WHERE symbol = ANY(%s::text[])
                      AND trade_date > %s::date
                      AND series IN ('EQ', 'BE')
                    ORDER BY symbol ASC, trade_date ASC, (series = 'EQ') DESC;
                    """,
                    (syms, start_date),
                )
            return [_serialize_for_json(r) for r in cur.fetchall()]


def put_weekly_report(report: dict, instance_id: str | None = None) -> None:
    """Upsert a weekly_reports row keyed by (instance_id, week_start)."""
    if get_settings().dry_run:
        return
    inst = _inst(instance_id)
    sql = """
    INSERT INTO weekly_reports (
        instance_id, week_start, week_end, version, status,
        stats, funnel, blockers, sensitivity, near_misses,
        agents, data_health, performance, config_snapshot, config_diff,
        regime, findings, narrative, report_md, updated_at
    ) VALUES (
        %s, %s::date, %s::date, %s, %s,
        %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb,
        %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb,
        %s::jsonb, %s::jsonb, %s::jsonb, %s, NOW()
    )
    ON CONFLICT (instance_id, week_start) DO UPDATE SET
        week_end = EXCLUDED.week_end,
        version = EXCLUDED.version,
        status = EXCLUDED.status,
        stats = EXCLUDED.stats,
        funnel = EXCLUDED.funnel,
        blockers = EXCLUDED.blockers,
        sensitivity = EXCLUDED.sensitivity,
        near_misses = EXCLUDED.near_misses,
        agents = EXCLUDED.agents,
        data_health = EXCLUDED.data_health,
        performance = EXCLUDED.performance,
        config_snapshot = EXCLUDED.config_snapshot,
        config_diff = EXCLUDED.config_diff,
        regime = EXCLUDED.regime,
        findings = EXCLUDED.findings,
        narrative = EXCLUDED.narrative,
        report_md = EXCLUDED.report_md,
        updated_at = NOW();
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    inst,
                    report["week_start"],
                    report["week_end"],
                    str(report.get("version", "2.0")),
                    str(report.get("status", "COMPLETE")),
                    json.dumps(_serialize_for_json(report.get("stats", {}))),
                    json.dumps(_serialize_for_json(report.get("funnel", {}))),
                    json.dumps(_serialize_for_json(report.get("blockers", {}))),
                    json.dumps(_serialize_for_json(report.get("sensitivity", {}))),
                    json.dumps(_serialize_for_json(report.get("near_misses", {}))),
                    json.dumps(_serialize_for_json(report.get("agents", {}))),
                    json.dumps(_serialize_for_json(report.get("data_health", {}))),
                    json.dumps(_serialize_for_json(report.get("performance", {}))),
                    json.dumps(_serialize_for_json(report.get("config_snapshot", {}))),
                    json.dumps(_serialize_for_json(report.get("config_diff", {}))),
                    json.dumps(_serialize_for_json(report.get("regime", {}))),
                    json.dumps(_serialize_for_json(report.get("findings", []))),
                    json.dumps(_serialize_for_json(report.get("narrative"))) if report.get("narrative") is not None else None,
                    str(report.get("report_md", "")),
                ),
            )
        conn.commit()


def get_weekly_report(week_start: str | None = None, instance_id: str | None = None) -> dict | None:
    """Fetch a weekly_reports row (latest if week_start is omitted)."""
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            if week_start:
                cur.execute(
                    "SELECT * FROM weekly_reports WHERE instance_id = %s AND week_start = %s::date LIMIT 1;",
                    (inst, week_start),
                )
            else:
                cur.execute(
                    "SELECT * FROM weekly_reports WHERE instance_id = %s ORDER BY week_start DESC LIMIT 1;",
                    (inst,),
                )
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


def get_previous_weekly_report(before_week_start: str, instance_id: str | None = None) -> dict | None:
    inst = _inst(instance_id)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM weekly_reports
                WHERE instance_id = %s AND week_start < %s::date
                ORDER BY week_start DESC LIMIT 1;
                """,
                (inst, before_week_start),
            )
            row = cur.fetchone()
            return _serialize_for_json(row) if row else None


# ─── Deterministic Screen: eod_bars, corporate_action_events, screen_results (008) ──

def upsert_eod_bars(rows: list[dict], *, chunk_size: int = 500) -> int:
    """Upsert full EQ-series Bhavcopy bars into `eod_bars` keyed by (symbol, date)."""
    if get_settings().dry_run or not rows:
        return 0
    row_ph = "(%s, %s::date, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    sql_prefix = """
    INSERT INTO eod_bars (
        symbol, date, series, open, high, low, close, prev_close,
        volume, traded_value, delivery_pct, isin
    ) VALUES
    """
    sql_suffix = """
    ON CONFLICT (symbol, date) DO UPDATE SET
        series = EXCLUDED.series,
        open = EXCLUDED.open,
        high = EXCLUDED.high,
        low = EXCLUDED.low,
        close = EXCLUDED.close,
        prev_close = EXCLUDED.prev_close,
        volume = EXCLUDED.volume,
        traded_value = EXCLUDED.traded_value,
        delivery_pct = EXCLUDED.delivery_pct,
        isin = COALESCE(NULLIF(EXCLUDED.isin, ''), eod_bars.isin);
    """
    params = [
        (
            str(r["symbol"]).upper(),
            str(r["date"])[:10],
            str(r.get("series", "EQ")).upper(),
            float(r["open"]),
            float(r["high"]),
            float(r["low"]),
            float(r["close"]),
            float(r["prev_close"]) if r.get("prev_close") is not None else None,
            int(r.get("volume", 0) or 0),
            float(r.get("traded_value", 0.0) or 0.0),
            float(r["delivery_pct"]) if r.get("delivery_pct") is not None else None,
            str(r.get("isin") or "").upper() or None,
        )
        for r in rows
    ]
    with _get_connection() as conn:
        with conn.cursor() as cur:
            for start in range(0, len(params), chunk_size):
                chunk = params[start : start + chunk_size]
                placeholders = ", ".join([row_ph] * len(chunk))
                flat = [val for tup in chunk for val in tup]
                cur.execute(f"{sql_prefix} {placeholders} {sql_suffix}", flat, prepare=False)
        conn.commit()
    return len(params)


def get_eod_distinct_dates(up_to_date: str | None = None, limit: int = 600) -> list[str]:
    """Return chronological distinct trading dates stored in `eod_bars`."""
    if up_to_date:
        sql = """
        SELECT DISTINCT date::text AS td
        FROM eod_bars
        WHERE date <= %s::date
        ORDER BY td DESC
        LIMIT %s;
        """
        args: tuple = (up_to_date, limit)
    else:
        sql = """
        SELECT DISTINCT date::text AS td
        FROM eod_bars
        ORDER BY td DESC
        LIMIT %s;
        """
        args = (limit,)
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            dates = [str(r["td"])[:10] for r in cur.fetchall()]
    dates.reverse()
    return dates


def get_eod_prev_closes(before_date: str) -> dict[str, float]:
    """Return the most recent stored close strictly before `before_date` for each symbol."""
    sql = """
    SELECT DISTINCT ON (symbol) symbol, close
    FROM eod_bars
    WHERE date < %s::date
    ORDER BY symbol, date DESC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (before_date,))
            return {str(r["symbol"]).upper(): float(r["close"]) for r in cur.fetchall()}


def get_eod_bars_range(start_date: str, end_date: str) -> list[dict]:
    """Load all rows from `eod_bars` with `start_date <= date <= end_date` ordered by symbol, date."""
    sql = """
    SELECT symbol, date::text AS date, series, open, high, low, close, prev_close,
           volume, traded_value, delivery_pct, isin
    FROM eod_bars
    WHERE date >= %s::date AND date <= %s::date
    ORDER BY symbol ASC, date ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (start_date, end_date))
            return [_serialize_for_json(r) for r in cur.fetchall()]


def get_eod_table_size_bytes() -> int:
    """Return total Postgres relation size (table + indexes) of `eod_bars` in bytes."""
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_total_relation_size('eod_bars') AS sz;")
            row = cur.fetchone()
            return int(row["sz"]) if row and row.get("sz") is not None else 0


def insert_corporate_action_events(events: list[dict]) -> int:
    """Insert/upsert detected corporate action events keyed by (symbol, date)."""
    if get_settings().dry_run or not events:
        return 0
    sql = """
    INSERT INTO corporate_action_events (
        symbol, date, factor, stored_prev_close, bhavcopy_prev_close
    ) VALUES (%s, %s::date, %s, %s, %s)
    ON CONFLICT (symbol, date) DO UPDATE SET
        factor = EXCLUDED.factor,
        stored_prev_close = EXCLUDED.stored_prev_close,
        bhavcopy_prev_close = EXCLUDED.bhavcopy_prev_close;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            for ev in events:
                cur.execute(
                    sql,
                    (
                        str(ev["symbol"]).upper(),
                        str(ev["date"])[:10],
                        float(ev["factor"]),
                        ev.get("stored_prev_close"),
                        ev.get("bhavcopy_prev_close"),
                    ),
                )
        conn.commit()
    return len(events)


def back_adjust_eod_bars(symbol: str, before_date: str, factor: float) -> int:
    """Back-adjust stored prices by `factor` and volume by `1/factor` for rows strictly before `before_date`."""
    if get_settings().dry_run or factor <= 0:
        return 0
    sql = """
    UPDATE eod_bars
    SET open = ROUND((open * %s)::numeric, 4),
        high = ROUND((high * %s)::numeric, 4),
        low = ROUND((low * %s)::numeric, 4),
        close = ROUND((close * %s)::numeric, 4),
        prev_close = CASE WHEN prev_close IS NOT NULL THEN ROUND((prev_close * %s)::numeric, 4) ELSE NULL END,
        volume = GREATEST(0, ROUND((volume / %s)::numeric))::bigint
    WHERE symbol = %s AND date < %s::date;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (factor, factor, factor, factor, factor, factor, symbol.upper(), before_date),
            )
            updated = cur.rowcount or 0
        conn.commit()
    return updated


def get_corporate_action_cooldown_symbols(up_to_date: str, cooldown_sessions: int = 5) -> set[str]:
    """Return symbols that had a corporate action event in the last `cooldown_sessions` trading dates <= `up_to_date`."""
    recent_dates = get_eod_distinct_dates(up_to_date=up_to_date, limit=cooldown_sessions)
    if not recent_dates:
        return set()
    sql = """
    SELECT DISTINCT symbol
    FROM corporate_action_events
    WHERE date = ANY(%s::date[]);
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (recent_dates,))
            return {str(r["symbol"]).upper() for r in cur.fetchall()}


def upsert_screen_results(rows: list[dict], instance_id: str | None = None, *, chunk_size: int = 250) -> int:
    """Upsert deterministic screen results keyed by (instance_id, date, symbol)."""
    if get_settings().dry_run or not rows:
        return 0
    inst = _inst(instance_id)
    row_ph = "(%s, %s::date, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, NOW())"
    sql_prefix = """
    INSERT INTO screen_results (
        instance_id, date, symbol, stage_reached, setups, features, levels,
        gate_results, rank, selected, reason, updated_at
    ) VALUES
    """
    sql_suffix = """
    ON CONFLICT (instance_id, date, symbol) DO UPDATE SET
        stage_reached = EXCLUDED.stage_reached,
        setups = EXCLUDED.setups,
        features = EXCLUDED.features,
        levels = EXCLUDED.levels,
        gate_results = EXCLUDED.gate_results,
        rank = EXCLUDED.rank,
        selected = EXCLUDED.selected,
        reason = EXCLUDED.reason,
        updated_at = NOW();
    """
    params = [
        (
            inst,
            str(r["date"])[:10],
            str(r["symbol"]).upper(),
            str(r.get("stage_reached", "setup")),
            json.dumps(_serialize_for_json(r.get("setups", []))),
            json.dumps(_serialize_for_json(r.get("features", {}))),
            json.dumps(_serialize_for_json(r.get("levels", {}))),
            json.dumps(_serialize_for_json(r.get("gate_results", {}))),
            r.get("rank"),
            bool(r.get("selected", False)),
            str(r.get("reason", "")),
        )
        for r in rows
    ]
    with _get_connection() as conn:
        with conn.cursor() as cur:
            for start in range(0, len(params), chunk_size):
                chunk = params[start : start + chunk_size]
                placeholders = ", ".join([row_ph] * len(chunk))
                flat = [val for tup in chunk for val in tup]
                cur.execute(f"{sql_prefix} {placeholders} {sql_suffix}", flat, prepare=False)
        conn.commit()
    return len(params)


def get_screen_results(date_str: str, instance_id: str | None = None) -> list[dict]:
    inst = _inst(instance_id)
    sql = """
    SELECT * FROM screen_results
    WHERE instance_id = %s AND date = %s::date
    ORDER BY selected DESC, rank ASC NULLS LAST, symbol ASC;
    """
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (inst, date_str))
            return [_serialize_for_json(r) for r in cur.fetchall()]
