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
import time
from datetime import datetime, date
from zoneinfo import ZoneInfo

from trader.config.settings import get_settings
from trader.config.tickers import UNIVERSE, get_ticker
from trader.ingestion.corporate_actions import fetch_corporate_actions
from trader.ingestion.fii_dii import fetch_fii_dii_flows
from trader.ingestion.market_data import (
    compute_technical_indicators,
    fetch_eod_ohlcv,
    fetch_nifty50_index,
)
from trader.ingestion.news import fetch_news_for_ticker
from trader.ledger.paper_trade import PaperTradingLedger
from trader.orchestration.graph import build_ticker_graph
from trader.orchestration.state import DailyRunState, empty_ticker_state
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


def _build_market_data(ticker: str, trade_date: date) -> dict:
    """
    Fetch OHLCV, compute technical indicators, and assemble the market_data dict
    that flows into the TickerState.
    """
    df = fetch_eod_ohlcv(ticker, days=30)
    if df.empty:
        raise ValueError(f"No OHLCV data for {ticker}")

    indicators = compute_technical_indicators(df)

    last_row = df.iloc[-1]
    close_price = float(last_row["close"])

    # Build last-5d OHLCV list for the technical agent
    last_5d = df.tail(5)[["date", "open", "high", "low", "close", "volume"]].copy()
    last_5d["date"] = last_5d["date"].astype(str)
    last_5d_list = last_5d.to_dict(orient="records")

    return {
        "close_price": close_price,
        "last_5d_ohlcv": last_5d_list,
        "macro_context": {},       # populated by _build_macro_context() in runner
        "known_fundamentals": {},  # Phase 1: empty; agents note staleness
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


def _load_ledger(trade_date_str: str) -> PaperTradingLedger:
    """
    Load the ledger from DynamoDB if a previous run exists, else start from scratch.
    Uses yesterday's NAV + today's open positions.
    """
    from datetime import date, timedelta

    settings = get_settings()
    today = date.fromisoformat(trade_date_str)
    yesterday = (today - timedelta(days=1)).isoformat()

    # Try to restore from yesterday's NAV snapshot
    nav_item = postgres.get_nav(yesterday)
    if nav_item is None:
        logger.info("No prior NAV found — initialising ledger from scratch.")
        return PaperTradingLedger.from_scratch(trade_date_str)

    # Load today's open positions from PostgreSQL
    position_items: list[dict] = postgres.get_open_positions()

    return PaperTradingLedger.from_snapshot(
        nav_item=nav_item,
        position_items=position_items,
        trade_date=trade_date_str,
    )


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
        }
        try:
            postgres.put_position(item)
        except Exception as e:
            logger.error("Failed to persist position for %s: %s", ticker, e)



def run_daily(trade_date_str: str | None = None) -> DailyRunState:
    """
    Execute the full daily pipeline for all 15 tickers.

    Args:
        trade_date_str: "yyyy-mm-dd"; defaults to today in IST.

    Returns:
        DailyRunState summarising the completed run.
    """
    from trader.storage.report import build_report, persist_report

    settings = get_settings()

    if trade_date_str is None:
        trade_date_str = datetime.now(IST).date().isoformat()

    started_at = datetime.now(IST).isoformat()
    run_errors: list[str] = []

    logger.info("=== Daily run starting for %s ===", trade_date_str)
    trade_date = date.fromisoformat(trade_date_str)

    # ── LLM backend pre-flight ─────────────────────────────────────────────────
    _log_llm_backends(settings)
    _check_ollama_if_needed(settings)

    # ── Idempotency check ─────────────────────────────────────────────────────
    if postgres.daily_run_already_completed(trade_date_str):
        logger.info("Daily run for %s already completed — exiting.", trade_date_str)
        return DailyRunState(
            run_date=trade_date_str,
            tickers=[t.symbol for t in UNIVERSE],
            ticker_states={},
            portfolio={},
            total_cost_usd=0.0,
            completed_at=None,
        )

    # ── Load shared data ───────────────────────────────────────────────────────
    logger.info("Fetching Nifty 50 index data…")
    try:
        nifty_df = fetch_nifty50_index(days=30)
    except Exception as e:
        logger.warning("Nifty 50 fetch failed: %s — macro context will be empty.", e)
        run_errors.append(f"Nifty50 fetch failed: {e}")
        nifty_df = None

    macro_ctx = _build_macro_context(nifty_df)

    logger.info("Fetching FII/DII flows…")
    try:
        fii_dii = fetch_fii_dii_flows(trade_date)
    except Exception as e:
        logger.warning("FII/DII fetch failed: %s — using zeros.", e)
        run_errors.append(f"FII/DII fetch failed: {e}")
        fii_dii = {"fii_net_buy_cr": 0.0, "dii_net_buy_cr": 0.0, "date": "", "source": "unavailable"}

    # ── Load ledger ────────────────────────────────────────────────────────────
    ledger = _load_ledger(trade_date_str)

    # Advance day: increment days_held for all open positions
    # Current prices needed; fetch from yesterday's close as proxy
    current_prices: dict[str, float] = {}
    for t in UNIVERSE:
        try:
            df = fetch_eod_ohlcv(t.symbol, days=2)
            if not df.empty:
                current_prices[t.symbol] = float(df.iloc[-1]["close"])
        except Exception:
            pass
    ledger.advance_day(current_prices)

    # ── Build the compiled graph (once, reused for all 15 tickers) ────────────
    daily_cost_ref: list[float] = [0.0]
    compiled_graph = build_ticker_graph(ledger, daily_cost_ref, trade_date_str)

    # ── Run per-ticker pipeline ────────────────────────────────────────────────
    run_state = DailyRunState(
        run_date=trade_date_str,
        tickers=[t.symbol for t in UNIVERSE],
        ticker_states={},
        portfolio={},
        total_cost_usd=0.0,
        completed_at=None,
    )

    for ticker_cfg in UNIVERSE:
        ticker = ticker_cfg.symbol
        logger.info("--- Processing %s (%s) ---", ticker, ticker_cfg.name)
        t0 = time.time()

        try:
            # ── Ingestion ──────────────────────────────────────────────────────
            market_data = _build_market_data(ticker, trade_date)
            market_data["macro_context"] = macro_ctx

            news_articles = fetch_news_for_ticker(
                ticker=ticker,
                company_name=ticker_cfg.name,
                agent_name="news_sentiment",
                hours_back=24,
            )
            try:
                corp_actions = fetch_corporate_actions(ticker, days_window=7)
            except Exception as e:
                logger.warning("Corp actions fetch failed for %s: %s", ticker, e)
                corp_actions = []

            # ── Assemble TickerState ───────────────────────────────────────────
            portfolio_snap = ledger.portfolio_snapshot({ticker: market_data["close_price"]})
            current_pos = ledger.current_position_for(ticker)

            # Auto-exit positions held beyond max_hold_days
            pos = ledger.positions.get(ticker)
            is_overdue = pos is not None and pos.qty > 0 and pos.days_held >= settings.max_hold_days

            state = empty_ticker_state(
                ticker=ticker,
                company_name=ticker_cfg.name,
                sector=ticker_cfg.sector,
            )
            state.update({
                "market_data": market_data,
                "news_articles": news_articles,
                "corporate_actions": corp_actions,
                "fii_dii": fii_dii,
                "portfolio_snapshot": portfolio_snap,
                "current_position": current_pos,
                "is_restricted": False,  # TODO: plug in real ASM/GSM check
            })

            # If overdue, force EXIT directly (skip LLM pipeline)
            if is_overdue:
                logger.info("[%s] Auto-EXIT: held %d days (max=%d)", ticker, pos.days_held, settings.max_hold_days)
                from trader.agents.models import pm_hold_fallback
                auto_exit = pm_hold_fallback(ticker).model_copy(update={
                    "decision": "EXIT",
                    "primary_thesis": f"Auto-exit: position held {pos.days_held} days (max {settings.max_hold_days}).",
                })
                state["pm_output"] = auto_exit.model_dump()
                # Simulate the fill manually
                fill = ledger.simulate_fill(
                    ticker=ticker,
                    decision="EXIT",
                    quantity_shares=0,  # uses pos.qty
                    close_price=market_data["close_price"],
                )
                if fill:
                    ledger.update_positions(fill)
                    state["simulated_fill"] = fill.as_dict()

            else:
                # ── Run LangGraph pipeline ─────────────────────────────────────
                result = compiled_graph.invoke(state)
                state = result

        except Exception as e:
            logger.exception("Pipeline failed for %s: %s", ticker, e)
            state["errors"] = state.get("errors", []) + [f"Pipeline error: {e}"]

        elapsed_ms = int((time.time() - t0) * 1000)
        state["processing_time_ms"] = elapsed_ms
        run_state["ticker_states"][ticker] = state

        total_ticker_cost = sum(
            v.get("cost_usd", 0.0) for v in state.get("tokens_used", {}).values()
        )
        run_state["total_cost_usd"] += total_ticker_cost

        # ── Per-ticker summary block ───────────────────────────────────────────
        _log_ticker_summary(ticker, state, elapsed_ms, run_state["total_cost_usd"])

    # ── End of run: persist positions + NAV ───────────────────────────────────
    _persist_open_positions(ledger, trade_date_str)

    nifty_close = 0.0
    nifty_1d_pct = macro_ctx.get("nifty_1d_pct", 0.0)
    if nifty_df is not None and not nifty_df.empty:
        nifty_close = float(nifty_df["close"].dropna().iloc[-1])

    prev_nav = None
    try:
        from datetime import timedelta
        prev_date = (date.fromisoformat(trade_date_str) - timedelta(days=1)).isoformat()
        prev_nav_item = postgres.get_nav(prev_date)
        if prev_nav_item:
            prev_nav = float(prev_nav_item.get("nav_inr", 0))
    except Exception:
        pass

    nav_snap = ledger.calculate_nav(
        current_prices={t.symbol: current_prices.get(t.symbol, 0.0) for t in UNIVERSE},
        previous_nav_inr=prev_nav,
    )

    skipped = sum(
        1 for s in run_state["ticker_states"].values() if s.get("skip_reason")
    )
    decisions_made = len(UNIVERSE) - skipped
    schema_errors = sum(len(s.get("errors", [])) for s in run_state["ticker_states"].values())

    nav_item = {
        "date": trade_date_str,
        **nav_snap.as_dict(),
        "nifty50_close": nifty_close,
        "nifty50_daily_return_pct": nifty_1d_pct,
        "total_llm_cost_usd_today": run_state["total_cost_usd"],
        "decisions_made": decisions_made,
        "decisions_skipped": skipped,
        "schema_error_count": schema_errors,
    }
    try:
        postgres.put_nav(nav_item)
    except Exception as e:
        logger.error("Failed to persist NAV for %s: %s", trade_date_str, e)

    if not settings.dry_run:
        _persist_precomputed_metrics(trade_date_str, settings)

    completed_at = datetime.now(IST).isoformat()
    run_state["completed_at"] = completed_at
    run_state["portfolio"] = nav_snap.as_dict()

    logger.info(
        "=== Run complete %s | NAV=₹%.0f | cost=$%.4f | %d tickers (%d skipped) ===",
        trade_date_str, nav_snap.nav_inr, run_state["total_cost_usd"], len(UNIVERSE), skipped,
    )

    # ── Persist comprehensive daily report ────────────────────────────────────
    try:
        report = build_report(
            run_state=run_state,
            macro_ctx=macro_ctx,
            fii_dii=fii_dii,
            nifty_close=nifty_close,
            started_at=started_at,
            run_errors=run_errors,
        )
        persist_report(report)
    except Exception as e:
        logger.error("Failed to build/persist daily report: %s", e)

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

        trades = postgres.get_all_trades()
        buy_values: dict[str, list[float]] = defaultdict(list)
        trade_pnls: list[float] = []
        for t in trades:
            sym = t.get("ticker", "")
            side = t.get("side", "")
            fill_price = _to_float(t.get("price") or t.get("fill_price", 0))
            qty = int(_to_float(t.get("qty", 0)))
            cost_inr = _to_float(t.get("cost_inr") or t.get("simulated_cost_inr", 0))
            if side == "BUY":
                buy_values[sym].append(fill_price * qty + cost_inr)
            elif side in ("EXIT", "SELL") and buy_values[sym]:
                entry_val = buy_values[sym].pop(0)
                trade_pnls.append(fill_price * qty - cost_inr - entry_val)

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
