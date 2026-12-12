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

from trader.alerts.slack import AlertEvent, send, send_batch
from trader.autopilot.gate import evaluate_autopilot_gate, rank_and_select_candidates
from trader.config.rules import get_effective_rules
from trader.config.settings import get_settings
from trader.discovery.calendar import check_corporate_events, is_nse_holiday
from trader.discovery.scanner import Candidate, scan_candidates
from trader.discovery.universe import get_liquid_universe, get_ticker_meta
from trader.ingestion.corporate_actions import fetch_corporate_actions
from trader.ingestion.fii_dii import fetch_fii_dii_flows
from trader.ingestion.market_data import (
    compute_technical_indicators,
    fetch_eod_ohlcv,
    fetch_nifty50_index,
)
from trader.ingestion.news import fetch_news_for_ticker
from trader.ledger.exits import evaluate_exit_bars, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger
from trader.levels.calculator import compute_levels_and_size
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
    settings = get_settings()
    if settings.is_mock:
        from trader.mock_data import mock_ohlcv_df
        df = mock_ohlcv_df(ticker, trade_date.isoformat(), days=30)
    else:
        df = fetch_eod_ohlcv(ticker, days=30)
    if df.empty:
        raise ValueError(f"No OHLCV data for {ticker}")

    indicators = compute_technical_indicators(df)

    last_row = df.iloc[-1]
    close_price = float(last_row["close"])

    # Build last-5d OHLCV list for the technical agent & full 30d bars for levels/gate
    last_5d = df.tail(5)[["date", "open", "high", "low", "close", "volume"]].copy()
    last_5d["date"] = last_5d["date"].astype(str)
    last_5d_list = last_5d.to_dict(orient="records")

    bars_df = df[["date", "open", "high", "low", "close", "volume"]].copy()
    bars_df["date"] = bars_df["date"].astype(str)
    bars_list = bars_df.to_dict(orient="records")

    tail_20 = bars_list[-20:] if len(bars_list) >= 20 else bars_list
    avg_tv_cr = (
        sum(float(b["close"]) * float(b.get("volume", 0)) for b in tail_20) / len(tail_20) / 1e7
        if tail_20 else 0.0
    )
    latest_date = str(bars_list[-1]["date"])[:10] if bars_list else ""

    return {
        "close_price": close_price,
        "last_5d_ohlcv": last_5d_list,
        "bars": bars_list,
        "avg_traded_value_cr": round(avg_tv_cr, 2),
        "latest_bar_date": latest_date,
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


def run_daily(trade_date_str: str | None = None) -> DailyRunState:
    """
    Execute the 6-step post-close autopilot pipeline:
      1. Fill queued pending orders at today's open + 3 bps slippage (with gap check)
      2. Check open positions for deterministic stop/target/time exits
      3. Mark open positions to market
      4. Discover candidates (NSE 500 + news + FII/DII) and run LangGraph research
      5. Compute deterministic levels & sizing, evaluate 14-rule gate, queue orders
      6. Persist positions, NAV, metrics, report, and send deterministic Slack alerts
    """
    from trader.storage.report import build_report, persist_report

    settings = get_settings()
    if trade_date_str is None:
        trade_date_str = datetime.now(IST).date().isoformat()

    started_at = datetime.now(IST).isoformat()
    run_errors: list[str] = []

    logger.info("=== Post-close run starting for %s ===", trade_date_str)
    trade_date = date.fromisoformat(trade_date_str)

    if not settings.is_mock and is_nse_holiday(trade_date_str):
        logger.info("NSE holiday (%s) — skipping post-close run.", trade_date_str)
        return DailyRunState(
            run_date=trade_date_str,
            tickers=[],
            ticker_states={},
            portfolio={},
            total_cost_usd=0.0,
            completed_at=datetime.now(IST).isoformat(),
        )

    # ── LLM backend pre-flight ─────────────────────────────────────────────────
    if settings.is_mock:
        logger.info("IS_MOCK=true — using mock market data, news, events, and LLM responses.")
    else:
        _log_llm_backends(settings)
        _check_ollama_if_needed(settings)

    # ── Idempotency check ─────────────────────────────────────────────────────
    if postgres.daily_run_already_completed(trade_date_str):
        logger.info("Daily run for %s already completed — exiting.", trade_date_str)
        return DailyRunState(
            run_date=trade_date_str,
            tickers=[],
            ticker_states={},
            portfolio={},
            total_cost_usd=0.0,
            completed_at=None,
        )

    rules, lessons_context = _load_effective_rules_and_lessons()
    alert_events: list[AlertEvent] = []

    # ── Load shared macro data ─────────────────────────────────────────────────
    if settings.is_mock:
        from trader.mock_data import mock_fii_dii, mock_nifty50_df
        nifty_df = mock_nifty50_df(trade_date_str, days=30)
        macro_ctx = _build_macro_context(nifty_df)
        macro_ctx["is_mock"] = True
        fii_dii = mock_fii_dii(trade_date)
    else:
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

    # ── Step 1: Fill queued orders at today's open ────────────────────────────
    try:
        queued_orders = postgres.get_pending_orders(status="QUEUED")
    except Exception as exc:
        logger.warning("Could not load pending_orders: %s", exc)
        queued_orders = []

    for order in queued_orders:
        sym = str(order.get("symbol", "")).upper()
        try:
            if settings.is_mock:
                from trader.mock_data import mock_ohlcv_df
                df = mock_ohlcv_df(sym, trade_date_str, days=5)
            else:
                df = fetch_eod_ohlcv(sym, days=5)
            bars = _df_to_bars(df)
            today_bars = [b for b in bars if str(b["date"])[:10] == trade_date_str]
            open_price = float((today_bars[-1] if today_bars else bars[-1])["open"]) if bars else 0.0
        except Exception as exc:
            logger.warning("Open price fetch failed for queued %s: %s", sym, exc)
            open_price = 0.0

        fill, exp_reason = ledger.fill_pending_order(
            order,
            open_price=open_price,
            trade_date=trade_date_str,
            max_positions=rules.max_open_positions,
        )
        if fill is not None:
            try:
                postgres.put_trade({**fill.as_dict(), "price": fill.fill_price, "cost_inr": fill.total_cost_inr})
                if order.get("id") is not None:
                    postgres.update_pending_order_status(
                        order["id"], "FILLED", filled_date=trade_date_str, filled_price=fill.fill_price
                    )
            except Exception as exc:
                logger.error("Failed to persist open fill for %s: %s", sym, exc)
            alert_events.append(AlertEvent(
                kind="FILL_BUY",
                severity="ACTION",
                run_date=trade_date_str,
                symbol=sym,
                payload={
                    "qty": fill.qty,
                    "fill_price": fill.fill_price,
                    "entry_low": order.get("entry_low", 0),
                    "entry_high": order.get("entry_high", 0),
                    "stop": order.get("stop", 0),
                    "target1": order.get("target1", 0),
                    "score": order.get("score", 0),
                    "thesis": order.get("thesis_summary", ""),
                },
            ))
        else:
            if order.get("id") is not None:
                try:
                    postgres.update_pending_order_status(order["id"], "EXPIRED", expiry_reason=exp_reason)
                except Exception as exc:
                    logger.error("Failed to mark order expired for %s: %s", sym, exc)
            alert_events.append(AlertEvent(
                kind="ORDER_EXPIRED",
                severity="INFO",
                run_date=trade_date_str,
                symbol=sym,
                payload={"reason": exp_reason or "gap rule"},
            ))

    # ── Step 2: Deterministic stop/target/time exits on open positions ────────
    current_prices: dict[str, float] = {}
    for sym, pos in list(ledger.positions.items()):
        if pos.qty <= 0:
            continue
        try:
            if settings.is_mock:
                from trader.mock_data import mock_ohlcv_df
                df = mock_ohlcv_df(sym, trade_date_str, days=30)
            else:
                df = fetch_eod_ohlcv(sym, days=30)
            bars = _df_to_bars(df)
            if bars:
                current_prices[sym] = float(bars[-1]["close"])
            trig = evaluate_exit_bars(pos, bars, is_restricted=False)
            if trig is not None:
                exit_fill = execute_exit(ledger, pos, trig)
                if exit_fill is not None:
                    try:
                        postgres.put_trade({**exit_fill.as_dict(), "price": exit_fill.fill_price, "cost_inr": exit_fill.total_cost_inr})
                        postgres.put_position({
                            "ticker": pos.ticker,
                            "qty": 0,
                            "avg_price": pos.avg_price,
                            "days_held": pos.days_held,
                            "current_price": exit_fill.fill_price,
                            "stop_loss_price": pos.stop_loss_price,
                            "target_price": pos.target_price,
                            "kill_conditions": pos.kill_conditions,
                            "entry_date": pos.entry_date,
                            "horizon_days": pos.horizon_days,
                            "sector": pos.sector,
                            "is_closed": True,
                            "status": trig.reason,
                            "exit_reason": trig.reason,
                            "entry_fill_date": pos.entry_fill_date,
                            "exit_date": trig.exit_date,
                            "exit_price": exit_fill.fill_price,
                            "realised_pnl_inr": pos.realised_pnl_inr,
                            "r_multiple": pos.r_multiple,
                        })
                    except Exception as exc:
                        logger.error("Failed to persist exit for %s: %s", sym, exc)
                    alert_events.append(AlertEvent(
                        kind=trig.reason if trig.reason in ("STOP_HIT", "TARGET_HIT", "TIME_EXIT") else "TIME_EXIT",
                        severity="ACTION",
                        run_date=trade_date_str,
                        symbol=sym,
                        payload={
                            "exit_price": exit_fill.fill_price,
                            "realised_pnl_inr": pos.realised_pnl_inr or 0.0,
                            "r_multiple": pos.r_multiple or 0.0,
                            "days_held": pos.days_held,
                            "gapped": trig.gapped,
                        },
                    ))
        except Exception as exc:
            logger.warning("Exit evaluation failed for %s: %s", sym, exc)

    # ── Step 3 & 4: Dynamic discovery + LangGraph research ────────────────────
    universe_bars: dict[str, list[dict]] = {}
    scan_metas = get_liquid_universe()[:10] if settings.is_mock else get_liquid_universe()[:30]
    for meta in scan_metas:
        try:
            if settings.is_mock:
                from trader.mock_data import mock_ohlcv_df
                df = mock_ohlcv_df(meta.symbol, trade_date_str, days=30)
            else:
                df = fetch_eod_ohlcv(meta.symbol, days=30)
            bars = _df_to_bars(df)
            if bars:
                universe_bars[meta.symbol] = bars
                current_prices.setdefault(meta.symbol, float(bars[-1]["close"]))
        except Exception:
            continue

    fii_net = float(fii_dii.get("fii_net_buy_cr", 0.0)) + float(fii_dii.get("dii_net_buy_cr", 0.0))
    candidates = scan_candidates(market_bars=universe_bars, fii_dii_net_cr=fii_net, max_candidates=8)

    # Always also evaluate currently open positions
    cand_map: dict[str, Candidate] = {c.symbol: c for c in candidates}
    for sym, pos in ledger.positions.items():
        if pos.qty > 0 and sym not in cand_map:
            meta = get_ticker_meta(sym)
            cand_map[sym] = Candidate(
                symbol=sym,
                name=meta.name,
                sector=meta.sector,
                trigger="Open position review",
                watch_out="Monitor stop and invalidation conditions.",
            )
    eval_list = list(cand_map.values())

    daily_cost_ref: list[float] = [0.0]
    if settings.is_mock:
        from trader.mock_data import MockTickerGraph
        compiled_graph = MockTickerGraph()
    else:
        compiled_graph = build_ticker_graph(ledger, daily_cost_ref, trade_date_str)

    run_state = DailyRunState(
        run_date=trade_date_str,
        tickers=[c.symbol for c in eval_list],
        ticker_states={},
        portfolio={},
        total_cost_usd=0.0,
        completed_at=None,
    )

    gate_passing: list[dict] = []
    watchlist_records: dict[str, dict] = {}

    for cand in eval_list:
        ticker = cand.symbol
        logger.info("--- Processing %s (%s) ---", ticker, cand.name)
        t0 = time.time()
        state = empty_ticker_state(ticker=ticker, company_name=cand.name, sector=cand.sector)

        try:
            market_data = _build_market_data(ticker, trade_date)
            market_data["macro_context"] = macro_ctx
            current_prices[ticker] = market_data["close_price"]

            if settings.is_mock:
                from trader.mock_data import mock_event_check, mock_news_for_ticker
                news_articles = mock_news_for_ticker(ticker, trade_date_str)
                corp_actions = []
            else:
                news_articles = fetch_news_for_ticker(
                    ticker=ticker, company_name=cand.name, agent_name="news_sentiment", hours_back=24
                )
                try:
                    corp_actions = fetch_corporate_actions(ticker, days_window=7)
                except Exception as e:
                    logger.warning("Corp actions fetch failed for %s: %s", ticker, e)
                    corp_actions = []

            portfolio_snap = ledger.portfolio_snapshot({ticker: market_data["close_price"]})
            current_pos = ledger.current_position_for(ticker)

            state.update({
                "market_data": market_data,
                "news_articles": news_articles,
                "corporate_actions": corp_actions,
                "fii_dii": fii_dii,
                "portfolio_snapshot": portfolio_snap,
                "current_position": current_pos,
                "lessons_context": lessons_context,
                "is_restricted": False,
            })

            state = compiled_graph.invoke(state)

            # ── Step 5: Deterministic levels & Autopilot Gate ──────────────────
            pm_out = state.get("pm_output") or {}
            sc_out = state.get("scorecard_output") or {}
            bars = market_data.get("bars", [])
            levels = compute_levels_and_size(
                bars=bars,
                nav_inr=portfolio_snap.get("nav_inr", rules.capital_inr),
                rules=rules,
                llm_stop=pm_out.get("stop_loss_price"),
                llm_target=pm_out.get("target_price"),
            )
            score_total = float(sc_out.get("weighted_total", 0.0))
            score_label = str(sc_out.get("label", "Avoid for now"))

            try:
                postgres.put_research_report({
                    "date": trade_date_str,
                    "symbol": ticker,
                    "thesis": sc_out.get("thesis", []),
                    "risks": sc_out.get("risks", []),
                    "scores": sc_out,
                    "levels": levels.as_dict(),
                    "sources": cand.source_links,
                    "raw_agents": {
                        "news": state.get("news_output"),
                        "technical": state.get("technical_output"),
                        "fundamentals": state.get("fundamentals_output"),
                        "bull_bear": state.get("bull_bear_output"),
                        "pm": pm_out,
                    },
                })
            except Exception as exc:
                logger.warning("Failed to persist research_report for %s: %s", ticker, exc)

            cb_status = ledger.check_circuit_breakers(
                ticker=ticker,
                is_restricted=state.get("is_restricted", False),
                daily_llm_cost_usd=daily_cost_ref[0],
            )
            if settings.is_mock:
                from trader.mock_data import mock_event_check
                event_check = mock_event_check(ticker)
            else:
                event_check = check_corporate_events(ticker, trade_date_str, rules.event_window_days)

            gate_res = evaluate_autopilot_gate(
                symbol=ticker,
                sector=cand.sector,
                run_date=trade_date_str,
                rules=rules,
                levels=levels,
                scorecard_total=score_total,
                pm_samples=state.get("pm_samples", []),
                news_output=state.get("news_output") or {},
                technical_output=state.get("technical_output") or {},
                fundamentals_output=state.get("fundamentals_output") or {},
                bull_bear_output=state.get("bull_bear_output") or {},
                nav_inr=portfolio_snap.get("nav_inr", rules.capital_inr),
                cash_inr=portfolio_snap.get("cash_inr", 0.0),
                open_positions_count=portfolio_snap.get("open_positions", 0),
                circuit_breaker_buy_blocked=cb_status.blocks_new_buy,
                circuit_breaker_reason=", ".join(cb_status.active_names()),
                is_restricted=state.get("is_restricted", False),
                avg_traded_value_cr=float(market_data.get("avg_traded_value_cr", 0.0)),
                event_check=event_check,
                data_is_fresh=True,
                is_circuit_locked=False,
                daily_llm_cost_usd=daily_cost_ref[0],
            )
            try:
                postgres.put_gate_result(gate_res.as_dict())
            except Exception as exc:
                logger.warning("Failed to persist gate_result for %s: %s", ticker, exc)

            wl_item = {
                "date": trade_date_str,
                "symbol": ticker,
                "name": cand.name,
                "sector": cand.sector,
                "trigger": cand.trigger,
                "watch_out": cand.watch_out,
                "already_ran": cand.already_ran,
                "score": score_total,
                "label": score_label,
                "status": "SKIPPED" if gate_res.outcome != "QUEUED" else "QUEUED",
                "skip_reasons": gate_res.failing_rules,
                "sources": cand.source_links,
            }
            watchlist_records[ticker] = wl_item

            if gate_res.passed:
                gate_passing.append({
                    "symbol": ticker,
                    "sector": cand.sector,
                    "score": score_total,
                    "net_rr": levels.net_rr,
                    "levels": levels,
                    "pm_out": pm_out,
                })

        except Exception as e:
            logger.exception("Pipeline failed for %s: %s", ticker, e)
            state["errors"] = state.get("errors", []) + [f"Pipeline error: {e}"]

        elapsed_ms = int((time.time() - t0) * 1000)
        state["processing_time_ms"] = elapsed_ms
        run_state["ticker_states"][ticker] = state
        run_state["total_cost_usd"] += sum(
            v.get("cost_usd", 0.0) for v in state.get("tokens_used", {}).values()
        )
        _log_ticker_summary(ticker, state, elapsed_ms, run_state["total_cost_usd"])

    # Rank gate-passing candidates & queue up to free slots / daily cap
    open_now = sum(1 for p in ledger.positions.values() if p.qty > 0)
    free_slots = max(0, rules.max_open_positions - open_now)
    selected, overflow = rank_and_select_candidates(gate_passing, free_slots=free_slots, remaining_daily_entries=2)

    for item in selected:
        lv = item["levels"]
        pm_out = item["pm_out"]
        try:
            postgres.put_pending_order({
                "created_date": trade_date_str,
                "symbol": item["symbol"],
                "qty": lv.qty,
                "entry_low": lv.entry_low,
                "entry_high": lv.entry_high,
                "stop": lv.stop_loss,
                "target1": lv.target1,
                "target2": lv.target2,
                "horizon_days": min(int(pm_out.get("horizon_days", 5)), rules.max_horizon_days),
                "sector": item["sector"],
                "kill_conditions": pm_out.get("kill_conditions", []),
                "thesis_summary": pm_out.get("primary_thesis", ""),
                "score": item["score"],
                "status": "QUEUED",
            })
        except Exception as exc:
            logger.error("Failed to queue pending_order for %s: %s", item["symbol"], exc)

    for item in overflow:
        sym = item["symbol"]
        if sym in watchlist_records:
            watchlist_records[sym]["status"] = "SKIPPED"
            watchlist_records[sym]["skip_reasons"] = ["no slot"]

    for wl in watchlist_records.values():
        try:
            postgres.put_watchlist_entry(wl)
        except Exception as exc:
            logger.warning("Failed to persist watchlist_entry for %s: %s", wl["symbol"], exc)

    # ── Step 6: Persist positions, NAV, metrics, report & alerts ──────────────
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

    nav_snap = ledger.calculate_nav(current_prices=current_prices, previous_nav_inr=prev_nav)
    skipped = sum(1 for s in run_state["ticker_states"].values() if s.get("skip_reason"))
    decisions_made = len(eval_list) - skipped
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
        "=== Run complete %s | NAV=₹%.0f | cost=$%.4f | %d candidates (%d queued) ===",
        trade_date_str, nav_snap.nav_inr, run_state["total_cost_usd"], len(eval_list), len(selected),
    )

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

    # Send individual alerts + post-close digest
    if alert_events:
        send_batch(alert_events)

    near_stop_syms = [
        p.ticker for p in ledger.positions.values()
        if p.qty > 0 and p.stop_loss_price > 0 and p.current_price > 0
        and ((p.current_price - p.stop_loss_price) / p.current_price) <= 0.015
    ]
    send(AlertEvent(
        kind="DIGEST_POST_CLOSE",
        severity="INFO",
        run_date=trade_date_str,
        payload={
            "nav_inr": nav_snap.nav_inr,
            "daily_return_pct": nav_snap.daily_return_pct,
            "cumulative_return_pct": nav_snap.cumulative_return_pct,
            "drawdown_pct": nav_snap.drawdown_pct,
            "open_positions": nav_snap.open_positions,
            "near_stop": ", ".join(near_stop_syms) if near_stop_syms else "none",
        },
    ))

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
