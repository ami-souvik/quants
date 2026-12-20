"""
Daily run orchestrator: runs the agent pipeline for all 15 tickers sequentially.

This module is the glue between:
- Data ingestion (market_data, news, fii_dii)
- The LangGraph per-ticker pipeline (graph.py)
- The PaperTradingLedger (position management)
- DynamoDB persistence (NAV snapshot at end of run)

Runs 15 tickers sequentially (not parallel) to:
- Stay within LLM rate limits
- Keep daily LLM cost observable
- Avoid Redis race conditions
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, date
from zoneinfo import ZoneInfo

from trader.alerts.slack import AlertEvent, send
from trader.config.settings import get_settings
from trader.discovery.calendar import is_nse_holiday, prev_trading_day
from trader.ingestion.bhavcopy import apply_split_events_to_ledger
from trader.ingestion.market_data import (
    compute_technical_indicators,
    fetch_eod_ohlcv,
)
from trader.ledger.paper_trade import PaperTradingLedger
from trader.orchestration.runtime import get_runtime
from trader.orchestration.state import DailyRunState
from trader.orchestration.steps.decide import run_decide_step
from trader.orchestration.steps.exits_step import run_exits_step
from trader.orchestration.steps.mark import run_mark_step
from trader.orchestration.steps.preflight import run_preflight
from trader.orchestration.steps.publish import run_publish_step
from trader.orchestration.steps.research import run_research_step
from trader.orchestration.steps.settle_orders import settle_queued_orders
from trader.storage import postgres

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# RBI repo rate (hardcoded; update when RBI changes it)
_RBI_RATE = 5.25


def _log_llm_backends(settings) -> None:
    """
    Log which LLM backend every agent will use, based on available API keys.
    Printed once at the start of each daily run so the operator can spot
    unexpected fallbacks immediately.
    """
    from trader.agents.news_sentiment import NewsSentimentAgent
    from trader.agents.technical import TechnicalAgent
    from trader.agents.fundamentals import FundamentalsAgent
    from trader.agents.bull_bear import BullBearAgent
    from trader.agents.portfolio_manager import PortfolioManagerAgent

    has_anthropic = bool(settings.anthropic_api_key)
    has_gemini    = bool(settings.gemini_api_key)

    def _backend(model: str) -> str:
        if model.startswith("ollama/"):
            return f"Ollama ({settings.ollama_base_url})"
        if model.startswith("anthropic/"):
            return model.replace("anthropic/", "") if has_anthropic else f"⚠ OLLAMA FALLBACK — set ANTHROPIC_API_KEY"
        if model.startswith("google/"):
            return model.replace("google/", "") if has_gemini else f"⚠ OLLAMA FALLBACK — set GEMINI_API_KEY"
        return f"⚠ OLLAMA FALLBACK (unrecognised prefix)"

    logger.info("─── LLM backend summary ─────────────────────────────────────────")
    for cls in [NewsSentimentAgent, TechnicalAgent, FundamentalsAgent, BullBearAgent, PortfolioManagerAgent]:
        # model is now an instance property (reads from settings), not a class attr
        agent = cls()
        model = agent.model
        logger.info("  %-22s %s → %s", cls.name, model, _backend(model))
    logger.info("─────────────────────────────────────────────────────────────────")


def _check_ollama_if_needed(settings) -> None:
    """
    If any agent will fall back to Ollama, verify the server is reachable
    before starting the 15-ticker loop. Raises RuntimeError immediately so
    the operator sees a clear message rather than 15× 5-second timeouts.
    """
    from trader.agents.news_sentiment import NewsSentimentAgent
    from trader.agents.technical import TechnicalAgent
    from trader.agents.fundamentals import FundamentalsAgent
    from trader.agents.bull_bear import BullBearAgent
    from trader.agents.portfolio_manager import PortfolioManagerAgent

    has_anthropic = bool(settings.anthropic_api_key)
    has_gemini    = bool(settings.gemini_api_key)

    def _needs_ollama(model: str) -> bool:
        if model.startswith("ollama/"):
            return True
        if model.startswith("anthropic/") and not has_anthropic:
            return True
        if model.startswith("google/") and not has_gemini:
            return True
        if not any(model.startswith(p) for p in ("anthropic/", "google/", "ollama/")):
            return True
        return False

    agents_needing_ollama = [
        cls.name for cls in
        [NewsSentimentAgent, TechnicalAgent, FundamentalsAgent, BullBearAgent, PortfolioManagerAgent]
        if _needs_ollama(cls().model)
    ]

    if not agents_needing_ollama:
        return  # all agents have cloud keys — no Ollama needed

    logger.info(
        "Agents using Ollama: %s — checking connectivity to %s …",
        ", ".join(agents_needing_ollama),
        settings.ollama_base_url,
    )

    import httpx
    try:
        r = httpx.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags",
            timeout=5.0,
        )
        r.raise_for_status()
        models = [m.get("name", "") for m in r.json().get("models", [])]
        logger.info("Ollama reachable. Available models: %s", models or "(none pulled yet)")

        # Warn if the configured model isn't pulled yet
        ollama_model = settings.ollama_model
        if models and not any(m.startswith(ollama_model.split(":")[0]) for m in models):
            logger.warning(
                "Configured OLLAMA_MODEL='%s' not found in Ollama. "
                "Pull it first: ollama pull %s",
                ollama_model, ollama_model,
            )
    except httpx.ConnectError:
        raise RuntimeError(
            f"\n\n"
            f"  ╔══════════════════════════════════════════════════════════════╗\n"
            f"  ║  OLLAMA UNREACHABLE — cannot start daily run                ║\n"
            f"  ╠══════════════════════════════════════════════════════════════╣\n"
            f"  ║  Server:  {settings.ollama_base_url:<50} ║\n"
            f"  ║  Model:   {settings.ollama_model:<50} ║\n"
            f"  ║                                                              ║\n"
            f"  ║  Agents needing Ollama: {', '.join(agents_needing_ollama):<37} ║\n"
            f"  ║                                                              ║\n"
            f"  ║  Fix one of:                                                 ║\n"
            f"  ║  1. Start Ollama on your server and pull the model           ║\n"
            f"  ║       ollama serve  &&  ollama pull {settings.ollama_model:<24} ║\n"
            f"  ║  2. Set the missing API key(s) in .env:                     ║\n"
            f"  ║       {'GEMINI_API_KEY=AIza...' if not has_gemini else 'ANTHROPIC_API_KEY=sk-ant-...':<52} ║\n"
            f"  ╚══════════════════════════════════════════════════════════════╝\n"
        )
    except httpx.TimeoutException:
        raise RuntimeError(
            f"Ollama at {settings.ollama_base_url} did not respond within 5 s. "
            f"Check the server is running and the IP/port is correct."
        )

    # ── Warm up the model ─────────────────────────────────────────────────────
    # The first inference request triggers model loading from disk into VRAM,
    # which can take 20–60 s for 7B+ models. Fire a tiny warm-up request NOW
    # so that cost doesn't land on RELIANCE ticker #1 and cause a timeout.
    _warmup_ollama(settings)


def _warmup_ollama(settings) -> None:
    """
    Send a tiny request to Ollama so the model is loaded into VRAM
    before the first real ticker call. This converts a per-ticker cold-start
    penalty (20–60 s) into a one-time startup cost.
    """
    import httpx

    raw_model = settings.ollama_model.replace("ollama/", "")
    url = f"{settings.ollama_base_url.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": raw_model,
        "messages": [{"role": "user", "content": "hi"}],
        "stream": False,
        "options": {"num_ctx": 128, "num_predict": 4},
    }
    logger.info("Warming up Ollama model '%s' (pre-loading into VRAM)…", raw_model)
    start = time.monotonic()
    try:
        read_timeout = float(settings.ollama_read_timeout)
        r = httpx.post(url, json=payload, timeout=httpx.Timeout(connect=5.0, read=read_timeout, write=5.0, pool=5.0))
        r.raise_for_status()
        elapsed = int((time.monotonic() - start) * 1000)
        logger.info("Ollama warm-up done in %d ms — model ready.", elapsed)
    except Exception as exc:
        # Warm-up failure is non-fatal — log and continue; the first real call will retry.
        logger.warning("Ollama warm-up failed (non-fatal): %s", exc)


def _get_usd_inr() -> float:
    """Fetch current USD/INR rate via yfinance."""
    try:
        import yfinance as yf
        df = yf.download("USDINR=X", period="2d", auto_adjust=True, progress=False)
        if isinstance(df.columns, __import__("pandas").MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.columns = [c.lower() for c in df.columns]
        return float(df["close"].dropna().iloc[-1])
    except Exception as e:
        logger.warning("USD/INR fetch failed: %s — using 84.0", e)
        return 84.0


def _log_ticker_summary(ticker: str, state: dict, elapsed_ms: int, cumulative_cost_usd: float) -> None:
    """
    Print a structured one-block summary for a completed ticker run.
    Covers skip reasons, agent signals, final decision, errors, and cost.
    """
    skip = state.get("skip_reason")
    errors = state.get("errors", [])
    tokens_used = state.get("tokens_used", {})
    ticker_cost = sum(v.get("cost_usd", 0.0) for v in tokens_used.values())

    if skip:
        logger.info("[%s] SKIPPED (%s) | %dms cost=$%.5f", ticker, skip, elapsed_ms, ticker_cost)
        return

    # Pull agent outputs safely
    news_out  = state.get("news_output") or {}
    tech_out  = state.get("technical_output") or {}
    fund_out  = state.get("fundamentals_output") or {}
    bb_out    = state.get("bull_bear_output") or {}
    pm_out    = state.get("pm_output") or {}

    news_label  = news_out.get("sentiment_label", "—")
    news_conf   = news_out.get("confidence", 0)
    tech_signal = tech_out.get("technical_signal", "—")
    tech_conf   = tech_out.get("confidence", 0)
    fund_bias   = fund_out.get("fundamental_bias", "—")
    fund_conf   = fund_out.get("confidence", 0)
    bb_winner   = bb_out.get("debate_winner", "—")
    bb_delta    = bb_out.get("conviction_delta", 0)
    pm_decision = pm_out.get("decision", "—")
    pm_conf     = pm_out.get("confidence", 0)
    pm_qty      = pm_out.get("quantity_shares", 0)
    pm_val      = pm_out.get("estimated_trade_value_inr", 0)
    pm_rr       = pm_out.get("risk_reward_ratio", 0)

    logger.info(
        "[%s] ┌── Ticker Summary ──────────────────────────────────────",
        ticker,
    )
    logger.info(
        "[%s] │  News:   %-18s conf=%.2f",
        ticker, news_label, news_conf,
    )
    logger.info(
        "[%s] │  Tech:   %-18s conf=%.2f",
        ticker, tech_signal, tech_conf,
    )
    logger.info(
        "[%s] │  Fund:   %-18s conf=%.2f",
        ticker, fund_bias, fund_conf,
    )
    logger.info(
        "[%s] │  Debate: winner=%-6s delta=%.2f",
        ticker, bb_winner, bb_delta,
    )
    logger.info(
        "[%s] │  ► PM:   %-10s qty=%d val=₹%.0f conf=%.2f RR=%.1f",
        ticker, pm_decision, pm_qty, pm_val, pm_conf, pm_rr,
    )
    if errors:
        for err in errors:
            logger.warning("[%s] │  ERROR: %s", ticker, err)
    logger.info(
        "[%s] └── %dms | cost=$%.5f | cumulative=$%.4f",
        ticker, elapsed_ms, ticker_cost, cumulative_cost_usd,
    )


def _build_market_data(ticker: str, trade_date: date, runtime=None) -> dict:
    """
    Fetch OHLCV, compute technical indicators (using split-adjusted history up to 300
    trading days when Bhavcopy cache is loaded), and assemble market_data for TickerState.
    """
    if runtime is not None and hasattr(runtime, "fetch_adjusted_df"):
        df = runtime.fetch_adjusted_df(ticker, trade_date.isoformat(), days=300)
    elif runtime is not None:
        df = runtime.fetch_ohlcv_df(ticker, trade_date.isoformat(), days=30)
    else:
        df = fetch_eod_ohlcv(ticker, days=30)
    if df.empty:
        raise ValueError(f"No OHLCV data for {ticker}")

    indicators = compute_technical_indicators(df)

    last_row = df.iloc[-1]
    close_price = float(last_row["close"])

    # Build last-5d OHLCV list for the technical agent & trailing 90d bars for levels/gate
    last_5d = df.tail(5)[["date", "open", "high", "low", "close", "volume"]].copy()
    last_5d["date"] = last_5d["date"].astype(str)
    last_5d_list = last_5d.to_dict(orient="records")

    bars_df = df.tail(90)[["date", "open", "high", "low", "close", "volume"]].copy()
    bars_df["date"] = bars_df["date"].astype(str)
    bars_list = bars_df.to_dict(orient="records")

    tail_20 = bars_list[-20:] if len(bars_list) >= 20 else bars_list
    avg_tv_cr = (
        sum(float(b["close"]) * float(b.get("volume", 0)) for b in tail_20) / len(tail_20) / 1e7
        if tail_20 else 0.0
    )
    latest_date = str(bars_list[-1]["date"])[:10] if bars_list else ""

    known_fundamentals: dict = {}
    if runtime is not None and hasattr(runtime, "fetch_fundamentals"):
        try:
            known_fundamentals = runtime.fetch_fundamentals(ticker, trade_date.isoformat()) or {}
        except Exception as exc:
            logger.warning("[market_data][%s] Fundamentals lookup failed (using empty): %s", ticker, exc)
            known_fundamentals = {}

    return {
        "close_price": close_price,
        "last_5d_ohlcv": last_5d_list,
        "bars": bars_list,
        "avg_traded_value_cr": round(avg_tv_cr, 2),
        "latest_bar_date": latest_date,
        "macro_context": {},       # populated by _build_macro_context() in runner
        "known_fundamentals": known_fundamentals,
        **indicators,
    }


def _build_macro_context(nifty_df) -> dict:
    """Build the macro_context dict from Nifty 50 index data."""
    if nifty_df is None or nifty_df.empty:
        return {
            "rbi_rate": _RBI_RATE,
            "usd_inr": 84.0,
            "nifty_1d_pct": 0.0,
            "nifty_5d_pct": 0.0,
        }

    closes = nifty_df["close"].dropna()
    nifty_1d_pct = float((closes.iloc[-1] - closes.iloc[-2]) / closes.iloc[-2] * 100) if len(closes) >= 2 else 0.0
    nifty_5d_pct = float((closes.iloc[-1] - closes.iloc[-5]) / closes.iloc[-5] * 100) if len(closes) >= 5 else 0.0

    return {
        "rbi_rate": _RBI_RATE,
        "usd_inr": _get_usd_inr(),
        "nifty_1d_pct": round(nifty_1d_pct, 4),
        "nifty_5d_pct": round(nifty_5d_pct, 4),
    }


def _persist_wallet_tx(tx) -> None:
    try:
        postgres.put_wallet_transaction({
            "tx_id": tx.tx_id,
            "side": tx.side,
            "amount_inr": tx.amount_inr,
            "balance_after_inr": tx.balance_after_inr,
            "reference": tx.reference,
            "metadata": tx.metadata,
        })
    except Exception as exc:
        logger.warning("Failed to persist wallet transaction %s: %s", tx.tx_id, exc)


def _load_ledger(trade_date_str: str) -> PaperTradingLedger:
    """
    Load the ledger from PostgreSQL using the most recent NAV snapshot strictly
    before `trade_date_str` (so weekends and holidays never reset portfolio state).
    Starts from scratch only when no prior NAV row exists for this instance.
    """
    from trader.wallet import PaperWallet

    nav_item = postgres.get_latest_nav_before(trade_date_str)
    if nav_item is None:
        logger.info("No prior NAV found before %s — initialising ledger from scratch.", trade_date_str)
        ledger = PaperTradingLedger.from_scratch(trade_date_str)
        ledger.wallet = PaperWallet(ledger.cash_inr, on_transaction=_persist_wallet_tx)
        return ledger

    # Load open positions from PostgreSQL for this instance
    position_items: list[dict] = postgres.get_open_positions()

    ledger = PaperTradingLedger.from_snapshot(
        nav_item=nav_item,
        position_items=position_items,
        trade_date=trade_date_str,
    )
    ledger.wallet = PaperWallet(ledger.cash_inr, on_transaction=_persist_wallet_tx)
    return ledger


def _persist_open_positions(ledger: PaperTradingLedger, date_str: str) -> None:
    """Write open position items to PostgreSQL at end of run."""
    for pos_dict in ledger.open_positions_as_dicts():
        ticker = pos_dict["ticker"]
        item = {
            "ticker": ticker,
            "qty": pos_dict["qty"],
            "avg_price": pos_dict["avg_price"],
            "entry_date": pos_dict["entry_date"],
            "days_held": pos_dict["days_held"],
            "horizon_days": pos_dict["horizon_days"],
            "stop_loss_price": pos_dict["stop_loss_price"],
            "target_price": pos_dict["target_price"],
            "kill_conditions": pos_dict["kill_conditions"],
            "sector": pos_dict.get("sector", ""),
            "current_price": pos_dict.get("current_price", pos_dict["avg_price"]),
            "unrealized_pnl_inr": pos_dict.get("unrealized_pnl_inr", 0.0),
            "unrealized_pnl_pct": pos_dict.get("unrealized_pnl_pct", 0.0),
            "entry_cost_inr": pos_dict.get("entry_cost_inr", 0.0),
        }
        try:
            postgres.put_position(item)
        except Exception as e:
            logger.error("Failed to persist position for %s: %s", ticker, e)



def _load_effective_rules_and_lessons():
    """Load profile, whitelisted overrides, and latest 5 lessons from Postgres."""
    profile = None
    overrides = {}
    lessons_text = ""
    try:
        profile = postgres.get_profile()
        overrides = postgres.get_rule_overrides()
        lessons = postgres.get_lessons(limit=5)
        if lessons:
            lessons_text = "\n".join(f"- [{l.get('week_start', '')}] {l.get('text', '')}" for l in lessons)
    except Exception as exc:
        logger.debug("Profile/lessons lookup skipped: %s", exc)
    rules = get_effective_rules(profile=profile, overrides=overrides)
    return rules, lessons_text


def _df_to_bars(df) -> list[dict]:
    if df is None or df.empty:
        return []
    sub = df[["date", "open", "high", "low", "close", "volume"]].copy()
    sub["date"] = sub["date"].astype(str)
    return sub.to_dict(orient="records")


def _fetch_bars_for_date(symbol: str, target_date: str, days: int = 30, runtime=None) -> list[dict]:
    if runtime is not None and hasattr(runtime, "fetch_execution_bars"):
        return runtime.fetch_execution_bars(symbol, target_date, days=days)
    if runtime is not None:
        df = runtime.fetch_ohlcv_df(symbol, target_date, days=days)
    else:
        df = fetch_eod_ohlcv(symbol, days=days)
    return _df_to_bars(df)


def _resolve_git_sha() -> str:
    """Resolve current git SHA from CI env or local git, never raising."""
    for env_key in ("GITHUB_SHA", "VERCEL_GIT_COMMIT_SHA"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val[:12]
    try:
        import subprocess
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"],
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        return out.decode("utf-8").strip() or "unknown"
    except Exception:
        return "unknown"


def _safe_agent_models_snapshot(settings) -> dict[str, Any]:
    """Return per-agent model names without any API keys or secrets."""
    return {
        "is_mock": bool(getattr(settings, "is_mock", False)),
        "news_sentiment": getattr(settings, "agent_model_news_sentiment", ""),
        "technical": getattr(settings, "agent_model_technical", ""),
        "fundamentals": getattr(settings, "agent_model_fundamentals", ""),
        "bull_bear": getattr(settings, "agent_model_bull_bear", ""),
        "scorecard": getattr(settings, "agent_model_fundamentals", ""),
        "portfolio_manager": getattr(settings, "agent_model_portfolio_manager", ""),
        "portfolio_manager_escalation": getattr(
            settings, "agent_model_portfolio_manager_escalation", ""
        ),
    }


def _run_catchup_if_needed(today_str: str, settings, runtime) -> None:
    """
    If prior trading days have no completed run, run Steps 0-3 only (oldest first)
    for up to 5 missed trading days. Beyond 5 missed days, emit RUN_FAILED.
    """
    if runtime.skip_holiday_checks or settings.dry_run:
        return
    try:
        nav_hist = postgres.get_nav_history()
        if not nav_hist:
            return
        last_completed = str(nav_hist[-1].get("date", ""))[:10]
    except Exception:
        return

    missed: list[str] = []
    cur = prev_trading_day(today_str)
    while cur.isoformat() > last_completed and len(missed) <= 6:
        if not is_nse_holiday(cur):
            missed.append(cur.isoformat())
        cur = prev_trading_day(cur)

    if len(missed) > 5:
        send(AlertEvent(
            kind="RUN_FAILED",
            severity="URGENT",
            run_date=today_str,
            payload={"job": "catchup", "error": f"Missed {len(missed)} trading days (>5 cap). Manual backfill needed."},
        ))
        missed = missed[:5]

    for missed_date in reversed(missed):
        logger.info("[catchup] Running Steps 0-3 for missed trading day %s", missed_date)
        pre = run_preflight(
            trade_date=missed_date,
            db=postgres,
            load_ledger_fn=_load_ledger,
            fetch_ref_bars_fn=lambda d: _fetch_bars_for_date("RELIANCE", d, days=5),
            settings=settings,
        )
        if not pre.should_run or pre.ledger is None or pre.rules is None:
            continue
        settle_queued_orders(
            trade_date=missed_date,
            ledger=pre.ledger,
            queued_orders=pre.queued_orders,
            max_open_positions=pre.rules.max_open_positions,
            db=postgres,
            fetch_bars_fn=lambda s, md=missed_date: _fetch_bars_for_date(s, md, days=10),
        )
        run_exits_step(
            trade_date=missed_date,
            ledger=pre.ledger,
            db=postgres,
            fetch_bars_fn=lambda s, md=missed_date: _fetch_bars_for_date(s, md, days=30),
        )
        holding_prices = {}
        for sym, pos in pre.ledger.positions.items():
            if pos.qty > 0:
                bars = _fetch_bars_for_date(sym, missed_date, days=5)
                if bars:
                    holding_prices[sym] = float(bars[-1]["close"])
        run_mark_step(
            trade_date=missed_date,
            ledger=pre.ledger,
            holding_prices=holding_prices,
            rules=pre.rules,
            db=postgres,
            persist_nav=True,
        )
        _persist_open_positions(pre.ledger, missed_date)


def _execute_deterministic_screen(
    *,
    trade_date_str: str,
    trade_date: date,
    rules,
    ledger: PaperTradingLedger,
    runtime,
    settings,
    db,
):
    """
    Sync full-EQ `eod_bars` (daily + up to 5 missed sessions), load history up to
    `trade_date_str`, and run Steps 3-5 deterministic screening.
    """
    from datetime import timedelta
    import pandas as pd
    from trader.config.screen import ScreenConfig
    from trader.data.eod_store import sync_eod_daily
    from trader.discovery.screen import fetch_nse_equity_master, run_deterministic_screen

    cfg = ScreenConfig()
    start_str = (trade_date - timedelta(days=260)).isoformat()
    backend = getattr(settings, "eod_store_backend", "postgres")
    ca_cooldown_from_sync: set[str] = set()

    if backend == "parquet":
        from trader.data.parquet_archive import (
            build_release_archive_from_settings,
            filter_archive_range,
            load_archive_df,
            sync_eod_archive_daily,
        )

        local_path = getattr(settings, "eod_archive_local_path", "data/eod_bars.parquet")
        max_sessions = int(getattr(settings, "eod_archive_max_sessions", 520))
        if not getattr(settings, "is_mock", False):
            release_client = build_release_archive_from_settings(settings)
            try:
                archive_df, sync_res = sync_eod_archive_daily(
                    trade_date_str,
                    local_path=local_path,
                    max_sessions=max_sessions,
                    release_client=release_client,
                    db=db,
                    config=cfg,
                    is_holiday_fn=runtime.is_holiday,
                    persist=not getattr(settings, "dry_run", False),
                )
                ca_cooldown_from_sync = {ev.symbol.upper() for ev in sync_res.corporate_actions}
                logger.info(
                    "[screen][parquet] Archive ready: %d total rows (%.2f MB), ingested=%d date(s)",
                    len(archive_df), sync_res.table_size_mb, len(sync_res.ingested_dates),
                )
            except Exception as exc:
                logger.warning("[screen][parquet] Sync failed (using local archive if present): %s", exc)
                archive_df = load_archive_df(local_path)
        else:
            archive_df = load_archive_df(local_path)

        bars_df = filter_archive_range(archive_df, start_str, trade_date_str)
    else:
        if not getattr(settings, "is_mock", False):
            try:
                sync_eod_daily(
                    trade_date_str,
                    db=db,
                    config=cfg,
                    is_holiday_fn=runtime.is_holiday,
                )
            except Exception as exc:
                logger.warning("[screen] Daily eod_bars sync failed (continuing with stored bars): %s", exc)

        # Load ~260 calendar days (~180 trading sessions) up to trade_date_str
        raw_rows = db.get_eod_bars_range(start_str, trade_date_str)
        bars_df = pd.DataFrame(raw_rows) if raw_rows else pd.DataFrame()

    cooldown_syms = set(ca_cooldown_from_sync)
    try:
        cooldown_syms |= set(db.get_corporate_action_cooldown_symbols(
            trade_date_str, cooldown_sessions=cfg.corporate_action_cooldown_sessions
        ))
    except Exception as exc:
        logger.warning("[screen] Corporate action cooldown lookup failed: %s", exc)

    equity_master = None
    if not getattr(settings, "is_mock", False):
        equity_master = fetch_nse_equity_master()

    nifty_df = None
    try:
        nifty_df = runtime.fetch_nifty_df(trade_date_str, days=120)
    except Exception as exc:
        logger.warning("[screen] Nifty 50 120d fetch failed for RS (using neutral RS): %s", exc)

    snap = ledger.portfolio_snapshot()
    screen_res = run_deterministic_screen(
        bars_df=bars_df,
        trade_date=trade_date_str,
        rules=rules,
        nav_inr=float(snap.get("nav_inr", rules.capital_inr)),
        config=cfg,
        nifty_df=nifty_df,
        cooldown_symbols=cooldown_syms,
        equity_master=equity_master,
        run_external_gates=True,
        event_check_fn=lambda s: runtime.check_events(s, trade_date_str, rules.event_window_days),
        restriction_status_fn=lambda s: runtime.check_restriction(s, trade_date_str, include_series=True),
        restriction_meta_fn=(
            (lambda s: runtime.get_restriction_diagnostic(s, trade_date_str, include_series=True))
            if hasattr(runtime, "get_restriction_diagnostic")
            else None
        ),
    )

    if screen_res.screen_rows and hasattr(db, "upsert_screen_results"):
        try:
            db.upsert_screen_results(screen_res.screen_rows)
        except Exception as exc:
            logger.warning("[screen] Failed to persist screen_results (non-fatal): %s", exc)

    return screen_res


def run_daily(trade_date_str: str | None = None) -> DailyRunState:
    """
    Thin orchestrator for the 6-step post-close autopilot pipeline (Steps 0-6).
    """
    from trader.storage.report import build_report, persist_report

    settings = get_settings()
    runtime = get_runtime(settings)
    if trade_date_str is None:
        trade_date_str = datetime.now(IST).date().isoformat()

    started_at = datetime.now(IST).isoformat()
    run_errors: list[str] = []
    logger.info("=== Post-close run starting for %s ===", trade_date_str)
    trade_date = date.fromisoformat(trade_date_str)

    _run_catchup_if_needed(trade_date_str, settings, runtime)

    all_alerts: list[AlertEvent] = []
    sync_res = None
    if hasattr(runtime, "prepare_market_bars"):
        sync_res = runtime.prepare_market_bars(
            trade_date_str, extra_symbols=set(), db=postgres, settings=settings
        )

    # Ingest any Bhavcopy that exists even if calendar flags a holiday (Muhurat / special session)
    effective_is_holiday = (lambda _d: False) if (sync_res is not None and sync_res.ready) else runtime.is_holiday

    if sync_res is not None and sync_res.used_yfinance_fallback:
        all_alerts.append(AlertEvent(
            kind="DATA_STALE",
            severity="URGENT",
            run_date=trade_date_str,
            payload={
                "feed": "nse_bhavcopy",
                "age": f"blocked on {trade_date_str}; yfinance fallback ({sync_res.universe_coverage}/{sync_res.universe_total})",
            },
        ))

    if sync_res is not None and not sync_res.ready and not effective_is_holiday(trade_date_str):
        alert = AlertEvent(
            kind="DATA_STALE",
            severity="URGENT",
            run_date=trade_date_str,
            payload={"feed": "nse_bhavcopy", "age": sync_res.stale_reason or f"missing {trade_date_str}"},
        )
        send(alert, is_holiday_fn=effective_is_holiday)
        raise RuntimeError(f"DATA_STALE for {trade_date_str}: {sync_res.stale_reason}")

    # ── Step 0: Preflight ─────────────────────────────────────────────────────
    pre = run_preflight(
        trade_date=trade_date_str,
        db=postgres,
        load_ledger_fn=_load_ledger,
        fetch_ref_bars_fn=lambda d: _fetch_bars_for_date("RELIANCE", d, days=5, runtime=runtime),
        is_holiday_fn=effective_is_holiday,
        settings=settings,
    )
    for alert in pre.alerts:
        send(alert, is_holiday_fn=effective_is_holiday)
    if not pre.should_run or pre.ledger is None or pre.rules is None:
        if pre.skip_reason == "STALE_DATA":
            raise RuntimeError(f"DATA_STALE for {trade_date_str}")
        return DailyRunState(
            run_date=trade_date_str,
            tickers=[],
            ticker_states={},
            portfolio={},
            total_cost_usd=0.0,
            completed_at=datetime.now(IST).isoformat() if pre.skip_reason == "HOLIDAY" else None,
        )

    rules = pre.rules
    ledger = pre.ledger

    # Apply ex-date split/bonus factors to open positions and queued orders before raw fills/exits
    if hasattr(runtime, "get_split_events"):
        applied_splits = apply_split_events_to_ledger(
            trade_date=trade_date_str,
            ledger=ledger,
            queued_orders=pre.queued_orders,
            split_events=runtime.get_split_events(),
        )
        if applied_splits:
            adjusted_syms = {ev.symbol.upper() for ev in applied_splits}
            for order in pre.queued_orders:
                if (
                    str(order.get("symbol", "")).upper() in adjusted_syms
                    and str(order.get("created_date", ""))[:10] < trade_date_str
                ):
                    try:
                        postgres.put_pending_order(order)
                    except Exception as exc:
                        logger.warning(
                            "[runner] Failed to persist split-adjusted pending_order %s: %s",
                            order.get("symbol"), exc,
                        )

    if hasattr(runtime, "preflight_llm"):
        runtime.preflight_llm(settings)
    else:
        _log_llm_backends(settings)
        _check_ollama_if_needed(settings)

    try:
        nifty_df = runtime.fetch_nifty_df(trade_date_str, days=30)
    except Exception as e:
        logger.warning("Nifty 50 fetch failed: %s — macro context will be empty.", e)
        run_errors.append(f"Nifty50 fetch failed: {e}")
        nifty_df = None
    macro_ctx = {**_build_macro_context(nifty_df), **runtime.macro_extras()}

    try:
        fii_dii = runtime.fetch_fii_dii(trade_date)
    except Exception as e:
        logger.warning("FII/DII fetch failed: %s — using zeros.", e)
        run_errors.append(f"FII/DII fetch failed: {e}")
        fii_dii = {"fii_net_buy_cr": 0.0, "dii_net_buy_cr": 0.0, "date": "", "source": "unavailable"}

    daily_cost_ref: list[float] = [0.0]
    compiled_graph = runtime.build_graph(ledger, daily_cost_ref, trade_date_str)

    # ── Step 1: Settle queued orders at today's open ──────────────────────────
    settle_res = settle_queued_orders(
        trade_date=trade_date_str,
        ledger=ledger,
        queued_orders=pre.queued_orders,
        max_open_positions=rules.max_open_positions,
        db=postgres,
        fetch_bars_fn=lambda s: _fetch_bars_for_date(s, trade_date_str, days=5, runtime=runtime),
    )
    all_alerts.extend(settle_res.alerts)

    # ── Step 2: Deterministic exits on open positions ─────────────────────────
    exit_res = run_exits_step(
        trade_date=trade_date_str,
        ledger=ledger,
        db=postgres,
        fetch_bars_fn=lambda s: _fetch_bars_for_date(s, trade_date_str, days=30, runtime=runtime),
        is_restricted_fn=lambda s: runtime.check_restriction(s, trade_date_str) == "RESTRICTED",
    )
    all_alerts.extend(exit_res.alerts)

    # ── Step 3: Mark to market & circuit breakers ─────────────────────────────
    holding_prices: dict[str, float] = {}
    for sym, pos in ledger.positions.items():
        if pos.qty > 0:
            bars = _fetch_bars_for_date(sym, trade_date_str, days=5, runtime=runtime)
            if bars:
                holding_prices[sym] = float(bars[-1]["close"])

    nifty_close = float(nifty_df["close"].dropna().iloc[-1]) if (nifty_df is not None and not nifty_df.empty) else 0.0
    nifty_1d_pct = macro_ctx.get("nifty_1d_pct", 0.0)

    mark_pre = run_mark_step(
        trade_date=trade_date_str,
        ledger=ledger,
        holding_prices=holding_prices,
        rules=rules,
        db=postgres,
        nifty_close=nifty_close,
        nifty_1d_pct=nifty_1d_pct,
        persist_nav=False,
    )
    all_alerts.extend(mark_pre.alerts)

    # ── Optional Deterministic Full-EQ Screen (legacy | shadow | deterministic) ─
    screen_mode = getattr(settings, "screen_mode", "legacy")
    logger.info("SCREEN MODE: %s", screen_mode)
    screen_res = None
    override_candidates = None
    override_scanned_count = None
    if screen_mode in ("shadow", "deterministic"):
        try:
            screen_res = _execute_deterministic_screen(
                trade_date_str=trade_date_str,
                trade_date=trade_date,
                rules=rules,
                ledger=ledger,
                runtime=runtime,
                settings=settings,
                db=postgres,
            )
            if screen_mode == "shadow":
                logger.info(
                    "[screen][shadow] Would select %d candidate(s): %s (keeping legacy candidates)",
                    len(screen_res.selected),
                    [c.symbol for c in screen_res.selected],
                )
            elif not screen_res.healthy:
                logger.warning(
                    "[screen][deterministic] Universe unhealthy (%s) — halting selection, exits managed.",
                    screen_res.unhealthy_reason,
                )
                send(
                    AlertEvent(
                        kind="UNIVERSE_DEGRADED",
                        severity="URGENT",
                        run_date=trade_date_str,
                        payload={
                            "reason": screen_res.unhealthy_reason,
                            "eligible_count": screen_res.funnel_counts.get("eligible_count", 0),
                            "median_count": screen_res.universe_result.median_eligible_20d or 0,
                        },
                    ),
                    is_holiday_fn=effective_is_holiday,
                )
                override_candidates = []
                override_scanned_count = int(screen_res.funnel_counts.get("universe_total", 0))
            else:
                override_candidates = screen_res.selected
                override_scanned_count = int(screen_res.funnel_counts.get("universe_total", 0))
        except Exception as exc:
            logger.warning(
                "[screen][%s] Screen failed (falling back to legacy candidates): %s",
                screen_mode, exc,
            )
            screen_res = None
            override_candidates = None
            override_scanned_count = None

    # ── Step 4: Discover & Research (the only LLM step) ─────────────────────
    research_res = run_research_step(
        trade_date=trade_date_str,
        rules=rules,
        ledger=ledger,
        compiled_graph=compiled_graph,
        daily_cost_ref=daily_cost_ref,
        macro_ctx=macro_ctx,
        fii_dii=fii_dii,
        lessons_context=pre.lessons_context,
        max_candidates=settings.max_research_candidates,
        fetch_bars_fn=lambda s: _fetch_bars_for_date(s, trade_date_str, days=30, runtime=runtime),
        build_market_data_fn=lambda s: _build_market_data(s, trade_date, runtime=runtime),
        fetch_news_fn=lambda s, n: runtime.fetch_news(s, n, trade_date_str),
        fetch_corp_actions_fn=runtime.fetch_corporate_actions,
        restriction_status_fn=lambda s: runtime.check_restriction(s, trade_date_str, include_series=True),
        fetch_scan_bars_fn=(lambda: runtime.fetch_scan_bars(trade_date_str)) if hasattr(runtime, "fetch_scan_bars") else None,
        override_candidates=override_candidates,
        override_scanned_count=override_scanned_count,
    )

    for sym, st in research_res.ticker_states.items():
        _log_ticker_summary(sym, st, st.get("processing_time_ms", 0), research_res.total_cost_usd)

    # ── Step 5: Deterministic levels, 14-rule gate, queue orders ──────────────
    decide_res = run_decide_step(
        trade_date=trade_date_str,
        rules=rules,
        ledger=ledger,
        candidates=research_res.candidates,
        ticker_states=research_res.ticker_states,
        daily_llm_cost_usd=research_res.total_cost_usd,
        weekly_return_pct=mark_pre.weekly_return_pct,
        stopped_out_dates=exit_res.stopped_out_dates,
        db=postgres,
        event_check_fn=lambda s: runtime.check_events(s, trade_date_str, rules.event_window_days),
        restriction_status_fn=lambda s: runtime.check_restriction(s, trade_date_str, include_series=True),
        restriction_meta_fn=(
            (lambda s: runtime.get_restriction_diagnostic(s, trade_date_str, include_series=True))
            if hasattr(runtime, "get_restriction_diagnostic")
            else None
        ),
        scanned_count=research_res.scanned_count,
    )

    if decide_res.unknown_alert_event is not None:
        send(decide_res.unknown_alert_event, is_holiday_fn=effective_is_holiday)

    if hasattr(postgres, "put_run_context"):
        try:
            postgres.put_run_context({
                "date": trade_date_str,
                "git_sha": _resolve_git_sha(),
                "agent_models": _safe_agent_models_snapshot(settings),
                "effective_rules": rules.model_dump(),
                "funnel": decide_res.funnel,
            })
        except Exception as exc:
            logger.warning("[runner] Failed to persist run_context (non-fatal): %s", exc)

    # Persist final NAV with decision/error counts
    skipped = sum(1 for s in research_res.ticker_states.values() if s.get("skip_reason"))
    decisions_made = len(research_res.candidates) - skipped
    schema_errors = sum(len(s.get("errors", [])) for s in research_res.ticker_states.values())

    mark_final = run_mark_step(
        trade_date=trade_date_str,
        ledger=ledger,
        holding_prices=holding_prices,
        rules=rules,
        db=postgres,
        nifty_close=nifty_close,
        nifty_1d_pct=nifty_1d_pct,
        daily_llm_cost_usd=research_res.total_cost_usd,
        decisions_made=decisions_made,
        decisions_skipped=skipped,
        schema_error_count=schema_errors,
        persist_nav=True,
    )

    completed_at = datetime.now(IST).isoformat()
    run_state = DailyRunState(
        run_date=trade_date_str,
        tickers=[c.symbol for c in research_res.candidates],
        ticker_states=research_res.ticker_states,
        portfolio=mark_final.nav_snapshot.as_dict(),
        total_cost_usd=research_res.total_cost_usd,
        completed_at=completed_at,
    )

    # Build run_funnel row for Step 6 persistence and daily digest summary line
    try:
        dur_s = round((datetime.fromisoformat(completed_at) - datetime.fromisoformat(started_at)).total_seconds(), 2)
    except Exception:
        dur_s = 0.0
    exits_by_reason: dict[str, int] = {}
    for ex_fill in exit_res.exits:
        reason = str(getattr(ex_fill, "reason", "EXIT") or "EXIT")
        exits_by_reason[reason] = exits_by_reason.get(reason, 0) + 1
    per_gate_f = decide_res.funnel.get("per_gate", {}) if isinstance(decide_res.funnel, dict) else {}
    top_blocker = ""
    top_fail_cnt = 0
    for gid, counts in per_gate_f.items():
        total_f = int(counts.get("FAIL", 0)) + int(counts.get("UNKNOWN", 0))
        if total_f > top_fail_cnt:
            top_fail_cnt = total_f
            top_blocker = gid
    univ_cov = sync_res.universe_coverage if sync_res is not None else research_res.scanned_count
    univ_tot = sync_res.universe_total if (sync_res is not None and sync_res.universe_total) else max(univ_cov, 1)
    bars_cov_pct = round((univ_cov / univ_tot) * 100.0, 2) if univ_tot > 0 else 0.0
    if settings.is_mock:
        bhav_src = "mock"
    elif sync_res is None:
        bhav_src = "yfinance_fallback"
    elif sync_res.used_yfinance_fallback:
        bhav_src = "yfinance_fallback"
    elif "udiff" in (sync_res.source or "").lower():
        bhav_src = "udiff"
    else:
        bhav_src = "primary"
    sc_f = screen_res.funnel_counts if screen_res is not None else {}
    effective_univ_cov = (
        int(sc_f["universe_total"])
        if screen_res is not None and sc_f.get("universe_total")
        else int(univ_cov)
    )
    run_funnel_row = {
        "run_date": trade_date_str,
        "universe_symbols_with_bars": effective_univ_cov,
        "bars_coverage_pct": bars_cov_pct,
        "bhavcopy_source": bhav_src,
        "scan_candidates": len(research_res.candidates),
        "scan_trigger_breakdown": decide_res.funnel.get("scan_trigger_breakdown", {}),
        "researched": int(decide_res.funnel.get("researched", 0)),
        "research_failed": int(decide_res.funnel.get("research_failed", 0)),
        "skipped_budget": int(decide_res.funnel.get("skipped_budget", 0)),
        "pm_buy": int(decide_res.funnel.get("pm_buy", 0)),
        "pm_hold": int(decide_res.funnel.get("pm_hold", 0)),
        "pm_other": int(decide_res.funnel.get("pm_other", 0)),
        "llm_fallback_count": int(decide_res.funnel.get("llm_fallback_count", 0)),
        "gate_evaluated": int(decide_res.funnel.get("gated_candidates", 0)),
        "gate_passed": int(decide_res.funnel.get("passed_all_gates", 0)),
        "queued": len(decide_res.selected_orders),
        "orders_filled": len(settle_res.fills),
        "orders_expired": len(settle_res.expired_symbols),
        "exits_by_reason": exits_by_reason,
        "llm_cost_usd": round(research_res.total_cost_usd, 6),
        "duration_seconds": dur_s,
        "top_blocker": top_blocker,
        "screen_mode": screen_mode,
        "universe_total": sc_f.get("universe_total"),
        "eligible_count": sc_f.get("eligible_count"),
        "setup_qualified_count": sc_f.get("setup_qualified_count"),
        "passed_g6_count": sc_f.get("passed_g6_count"),
        "passed_g7_count": sc_f.get("passed_g7_count"),
        "passed_external_count": sc_f.get("passed_external_count"),
        "selected_count": sc_f.get("selected_count"),
        "data_flags": {
            "stale_data": any("stale" in e.lower() for e in run_errors),
            "used_yfinance_fallback": bool(sync_res.used_yfinance_fallback) if sync_res is not None else False,
            "asm_unknown_count": int(decide_res.funnel.get("asm_unknown_count", 0)),
            "event_unknown_count": int(decide_res.funnel.get("event_unknown_count", 0)),
            "run_errors_count": len(run_errors),
            "screen_mode": screen_mode,
            "universe_healthy": bool(screen_res.healthy) if screen_res is not None else True,
        },
    }

    # ── Step 6: Publish ───────────────────────────────────────────────────────
    run_publish_step(
        trade_date=trade_date_str,
        ledger=ledger,
        nav_snap=mark_final.nav_snapshot,
        research_records=decide_res.research_records,
        watchlist_records=decide_res.watchlist_records,
        alert_events=all_alerts,
        run_state=run_state,
        macro_ctx=macro_ctx,
        fii_dii=fii_dii,
        nifty_close=nifty_close,
        started_at=started_at,
        run_errors=run_errors,
        db=postgres,
        persist_positions_fn=_persist_open_positions,
        persist_metrics_fn=lambda: _persist_precomputed_metrics(trade_date_str, settings),
        build_report_fn=build_report,
        persist_report_fn=persist_report,
        is_holiday_fn=effective_is_holiday,
        dry_run=settings.dry_run,
        run_funnel_row=run_funnel_row,
    )

    logger.info(
        "=== Run complete %s | NAV=₹%.0f | cost=$%.4f | %d candidates (%d queued) ===",
        trade_date_str, mark_final.nav_snapshot.nav_inr, research_res.total_cost_usd,
        len(research_res.candidates), len(decide_res.selected_orders),
    )
    return run_state


def _persist_precomputed_metrics(trade_date_str: str, settings) -> None:
    """Compute and persist portfolio-level metrics & benchmarks for dashboard reads."""
    try:
        from collections import defaultdict
        from trader.metrics.benchmarks import compute_nifty_tri_benchmark
        from trader.metrics.performance import (
            _to_float,
            calculate_avg_win_loss_ratio,
            calculate_max_drawdown,
            calculate_max_drawdown_current,
            calculate_per_agent_hit_rate,
            calculate_profit_factor,
            calculate_sharpe,
            calculate_sortino,
            calculate_win_rate,
        )

        nav_history = postgres.get_nav_history()
        if not nav_history:
            return

        daily_returns = [_to_float(n.get("daily_return_pct", 0)) / 100 for n in nav_history]
        nav_series = [_to_float(n.get("nav_inr", settings.initial_capital_inr)) for n in nav_history]

        from trader.ledger.exits import compute_realised_pnl_inr
        trades = postgres.get_all_trades()
        buy_lots: dict[str, list[tuple[float, int, float]]] = defaultdict(list)
        trade_pnls: list[float] = []
        for t in trades:
            sym = str(t.get("ticker", "")).upper()
            side = t.get("side", "")
            fill_price = _to_float(t.get("price") or t.get("fill_price", 0))
            qty = int(_to_float(t.get("qty", 0)))
            cost_inr = _to_float(t.get("cost_inr") or t.get("simulated_cost_inr", 0))
            if side == "BUY" and qty > 0:
                buy_lots[sym].append((fill_price, qty, cost_inr))
            elif side in ("EXIT", "SELL") and buy_lots[sym]:
                entry_price, entry_qty, entry_cost = buy_lots[sym].pop(0)
                trade_pnls.append(
                    compute_realised_pnl_inr(
                        entry_avg_price=entry_price,
                        qty=min(qty, entry_qty) if qty > 0 else entry_qty,
                        exit_price=fill_price,
                        exit_cost_inr=cost_inr,
                        entry_cost_inr=entry_cost,
                    )
                )

        all_decisions: list[dict] = []
        for nav in nav_history:
            ds = str(nav.get("date", ""))
            if ds:
                try:
                    all_decisions.extend(postgres.get_decisions_for_date(ds))
                except Exception:
                    pass

        hit_rates = calculate_per_agent_hit_rate(all_decisions, nav_history)
        agent_hit_rates = [
            {
                "agent": name,
                "hit_rate": stats["hit_rate"],
                "n_calls": stats["n_calls"],
                "avg_confidence": stats["avg_confidence"],
            }
            for name, stats in hit_rates.items()
        ]

        cost_map: dict[tuple[str, str], dict] = {}
        for dec in all_decisions:
            agent_name = dec.get("agent") or "Unknown"
            model = dec.get("model", "unknown")
            key = (agent_name, model)
            if key not in cost_map:
                cost_map[key] = {
                    "total_cost_usd": 0.0,
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "call_count": 0,
                }
            cost_map[key]["total_cost_usd"] += _to_float(dec.get("cost_usd", 0))
            cost_map[key]["total_input_tokens"] += int(_to_float(dec.get("input_tokens", 0)))
            cost_map[key]["total_output_tokens"] += int(_to_float(dec.get("output_tokens", 0)))
            cost_map[key]["call_count"] += 1

        agent_cost_breakdown = [
            {
                "agent": agent,
                "model": model,
                "total_cost_usd": round(stats["total_cost_usd"], 6),
                "total_input_tokens": stats["total_input_tokens"],
                "total_output_tokens": stats["total_output_tokens"],
                "call_count": stats["call_count"],
            }
            for (agent, model), stats in sorted(cost_map.items())
        ]

        nifty_benchmark = compute_nifty_tri_benchmark(nav_history)

        postgres.put_portfolio_metrics({
            "run_date": trade_date_str,
            "initial_capital_inr": settings.initial_capital_inr,
            "sharpe": calculate_sharpe(daily_returns),
            "sortino": calculate_sortino(daily_returns),
            "max_drawdown_pct": calculate_max_drawdown(nav_series),
            "current_drawdown_pct": calculate_max_drawdown_current(nav_series),
            "win_rate": calculate_win_rate(trade_pnls),
            "profit_factor": calculate_profit_factor(trade_pnls),
            "avg_win_loss_ratio": calculate_avg_win_loss_ratio(trade_pnls),
            "total_trades": len(trades),
            "total_llm_cost_usd": sum(_to_float(n.get("total_llm_cost_usd_today", 0)) for n in nav_history),
            "days_running": len(daily_returns),
            "benchmark_comparison": {
                "nifty50_tri": nifty_benchmark,
                "equal_weight": [],
                "momentum_5d": [],
                "mean_reversion_5d": [],
                "buy_and_hold": [],
            },
            "agent_hit_rates": agent_hit_rates,
            "agent_cost_breakdown": agent_cost_breakdown,
        })
        logger.info("Precomputed portfolio_metrics persisted for %s", trade_date_str)
    except Exception as exc:
        logger.error("Failed to compute/persist portfolio_metrics for %s: %s", trade_date_str, exc)
