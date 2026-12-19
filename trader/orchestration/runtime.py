"""
Purpose: LiveRuntime wrapper for production/paper runs (selected at root when IS_MOCK=false).
Reads: bhavcopy_bars, market_data, news, fii_dii, corporate_actions, restrictions, calendar, graph.
Writes: bhavcopy_bars (via prepare_market_bars).
Called by: trader/orchestration/runner.py, trader/pre_market.py
Docs: docs/02-architecture.md
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from trader.discovery.calendar import EventCheckResult, check_corporate_events, is_nse_holiday
from trader.discovery.universe import get_liquid_universe, get_ticker_meta
from trader.ingestion.bhavcopy import (
    BhavcopySyncResult,
    SplitEvent,
    load_universe_bars_from_db,
    sync_bhavcopy_history,
)
from trader.ingestion.corporate_actions import fetch_corporate_actions
from trader.ingestion.fii_dii import fetch_fii_dii_flows
from trader.ingestion.fundamentals import fetch_fundamentals
from trader.ingestion.market_data import fetch_eod_ohlcv, fetch_nifty50_index
from trader.ingestion.news import fetch_news_for_ticker
from trader.ingestion.restrictions import check_restriction_status, get_restriction_meta
from trader.orchestration.graph import build_ticker_graph

logger = logging.getLogger(__name__)


def _df_to_bars(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    cols = [c for c in ("date", "open", "high", "low", "close", "volume") if c in df.columns]
    sub = df[cols].copy()
    if "date" in sub.columns:
        sub["date"] = sub["date"].astype(str)
    return sub.to_dict(orient="records")


class LiveRuntime:
    """Default runtime connecting to Bhavcopy EOD store, real market feeds, calendars, and LLM agents."""

    skip_holiday_checks: bool = False
    universe_scan_limit: int = 30

    def __init__(self) -> None:
        self._bhavcopy_synced_date: str = ""
        self._bhavcopy_raw: dict[str, list[dict[str, Any]]] = {}
        self._bhavcopy_adj: dict[str, list[dict[str, Any]]] = {}
        self._bhavcopy_splits: dict[str, list[SplitEvent]] = {}
        self._bhavcopy_series: dict[str, str] = {}

    def prepare_market_bars(
        self,
        trade_date: str,
        *,
        extra_symbols: set[str] | None = None,
        db: Any = None,
        settings: Any = None,
    ) -> BhavcopySyncResult | None:
        """
        Sync NSE Bhavcopy history (`sec_bhavdata_full_{ddmmyyyy}.csv`) into Postgres
        and hydrate in-memory raw + split-adjusted bar caches for `trade_date`.
        """
        if settings is not None and not getattr(settings, "bhavcopy_enabled", True):
            return None

        lookback = getattr(settings, "bhavcopy_lookback_days", 300) if settings else 300
        poll_attempts = getattr(settings, "bhavcopy_poll_attempts", 1) if settings else 1
        poll_interval = getattr(settings, "bhavcopy_poll_interval_seconds", 0.0) if settings else 0.0

        sync_res = sync_bhavcopy_history(
            trade_date,
            extra_symbols=extra_symbols,
            lookback_trading_days=lookback,
            poll_attempts=poll_attempts,
            poll_interval_seconds=poll_interval,
            db=db,
            is_holiday_fn=self.is_holiday,
        )
        if sync_res.ready:
            raw_map, adj_map, splits_map = load_universe_bars_from_db(
                trade_date, trading_days=lookback, db=db
            )
            self._bhavcopy_raw = raw_map
            self._bhavcopy_adj = adj_map
            self._bhavcopy_splits = splits_map
            self._bhavcopy_series = {
                sym: str(bars[-1].get("series", "EQ")).upper()
                for sym, bars in raw_map.items()
                if bars
            }
            self._bhavcopy_synced_date = trade_date
            logger.info(
                "[bhavcopy] Loaded %d symbols (%d split events) up to %s",
                len(raw_map), sum(len(v) for v in splits_map.values()), trade_date,
            )
        return sync_res

    def get_split_events(self) -> dict[str, list[SplitEvent]]:
        return self._bhavcopy_splits

    def get_symbol_series(self, symbol: str) -> str:
        sym = symbol.strip().upper()
        if sym in self._bhavcopy_series:
            return self._bhavcopy_series[sym]
        return get_ticker_meta(sym).series

    def is_holiday(self, trade_date: str) -> bool:
        return is_nse_holiday(trade_date)

    def fetch_ohlcv_df(self, symbol: str, trade_date: str, days: int = 30) -> pd.DataFrame:
        return fetch_eod_ohlcv(symbol, days=days)

    def fetch_execution_bars(self, symbol: str, trade_date: str, days: int = 30) -> list[dict[str, Any]]:
        """Raw (unadjusted) bars for Steps 0-3 (preflight freshness, fills, exits, MTM NAV)."""
        sym = symbol.strip().upper()
        if self._bhavcopy_synced_date == trade_date and sym in self._bhavcopy_raw:
            return self._bhavcopy_raw[sym][-days:]
        return _df_to_bars(self.fetch_ohlcv_df(sym, trade_date, days=days))

    def fetch_scan_bars(self, trade_date: str) -> dict[str, list[dict[str, Any]]]:
        """
        21-day trailing split-adjusted bars across the full NIFTY 500 equity universe
        for Step 4 Stage 1 (`scan_candidates`). Falls back to yfinance loop only when
        Bhavcopy store is disabled/unavailable.
        """
        if self._bhavcopy_synced_date == trade_date and self._bhavcopy_adj:
            return {sym: bars[-21:] for sym, bars in self._bhavcopy_adj.items()}

        bars_map: dict[str, list[dict[str, Any]]] = {}
        for meta in get_liquid_universe()[: self.universe_scan_limit]:
            try:
                bars = _df_to_bars(self.fetch_ohlcv_df(meta.symbol, trade_date, days=30))
                if bars:
                    bars_map[meta.symbol] = bars
            except Exception:
                continue
        return bars_map

    def fetch_adjusted_df(self, symbol: str, trade_date: str, days: int = 300) -> pd.DataFrame:
        """
        Split-adjusted OHLCV DataFrame (up to 300 trading days) for Step 4 Stage 2
        indicators & deterministic levels; falls back to yfinance if symbol lacks >=20 rows.
        """
        sym = symbol.strip().upper()
        if self._bhavcopy_synced_date == trade_date and sym in self._bhavcopy_adj:
            bars = self._bhavcopy_adj[sym][-days:]
            if len(bars) >= 20:
                df = pd.DataFrame(bars)
                df["date"] = pd.to_datetime(df["date"]).dt.date
                return df[["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)
        return self.fetch_ohlcv_df(sym, trade_date, days=min(days, 60))

    def fetch_nifty_df(self, trade_date: str, days: int = 30) -> pd.DataFrame | None:
        return fetch_nifty50_index(days=days)

    def fetch_fii_dii(self, trade_date: date) -> dict[str, Any]:
        return fetch_fii_dii_flows(trade_date)

    def fetch_news(self, symbol: str, company_name: str, trade_date: str) -> list[dict[str, Any]]:
        return fetch_news_for_ticker(
            ticker=symbol,
            company_name=company_name,
            agent_name="news_sentiment",
            hours_back=72,
            trade_date=trade_date,
        )

    def fetch_fundamentals(self, symbol: str, trade_date: str) -> dict[str, Any]:
        return fetch_fundamentals(symbol, trade_date=trade_date)

    def fetch_corporate_actions(self, symbol: str) -> list[dict[str, Any]]:
        return fetch_corporate_actions(symbol, days_window=7)

    def check_events(self, symbol: str, trade_date: str, window_days: int) -> EventCheckResult:
        return check_corporate_events(symbol, trade_date, window_days)

    def check_restriction(self, symbol: str, trade_date: str, *, include_series: bool = False) -> str:
        series = self.get_symbol_series(symbol) if include_series else ""
        return check_restriction_status(symbol, trade_date, series=series)

    def get_restriction_diagnostic(self, symbol: str, trade_date: str, *, include_series: bool = False) -> dict[str, Any]:
        series = self.get_symbol_series(symbol) if include_series else ""
        src, err = get_restriction_meta(trade_date, series=series)
        return {"source": src, "error": err, "series": series or "EQ"}

    def build_graph(self, ledger: Any, daily_cost_ref: list[float], trade_date: str):
        return build_ticker_graph(ledger, daily_cost_ref, trade_date)

    def macro_extras(self) -> dict[str, Any]:
        return {}


def get_runtime(settings: Any):
    """Root factory: return MockRuntime if settings.is_mock else LiveRuntime."""
    if getattr(settings, "is_mock", False):
        from trader.mock import MockRuntime
        return MockRuntime()
    return LiveRuntime()
