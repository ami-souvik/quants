"""
Purpose: MockRuntime wrapper implementing all external data/LLM/calendar calls for IS_MOCK=true.
Reads: trader/mock/data.py, trader/mock/graph.py
Writes: none.
Called by: trader/orchestration/runner.py, trader/pre_market.py
Docs: docs/MOCK_E2E_GUIDE.md
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from trader.discovery.calendar import EventCheckResult
from trader.discovery.universe import get_liquid_universe, get_ticker_meta
from trader.mock.data import (
    mock_event_check,
    mock_fii_dii,
    mock_news_for_ticker,
    mock_nifty50_df,
    mock_ohlcv_df,
)
from trader.mock.graph import MockTickerGraph

logger = logging.getLogger(__name__)


class MockRuntime:
    """
    Drop-in mock runtime selected at the entry point when IS_MOCK=true.
    All business logic receives this wrapper instead of checking is_mock flags.
    """

    skip_holiday_checks: bool = True
    universe_scan_limit: int = 10

    def prepare_market_bars(self, trade_date: str, **_kwargs) -> None:
        return None

    def get_split_events(self) -> dict[str, list[Any]]:
        return {}

    def get_symbol_series(self, symbol: str) -> str:
        return get_ticker_meta(symbol).series

    def preflight_llm(self, settings: Any) -> None:
        logger.info("IS_MOCK=true — using MockRuntime (zero network / LLM calls).")

    def is_holiday(self, trade_date: str) -> bool:
        return False

    def fetch_ohlcv_df(self, symbol: str, trade_date: str, days: int = 30) -> pd.DataFrame:
        return mock_ohlcv_df(symbol, trade_date, days=days)

    def fetch_execution_bars(self, symbol: str, trade_date: str, days: int = 30) -> list[dict[str, Any]]:
        df = self.fetch_ohlcv_df(symbol, trade_date, days=days)
        if df is None or df.empty:
            return []
        sub = df[["date", "open", "high", "low", "close", "volume"]].copy()
        sub["date"] = sub["date"].astype(str)
        return sub.to_dict(orient="records")

    def fetch_scan_bars(self, trade_date: str) -> dict[str, list[dict[str, Any]]]:
        bars_map: dict[str, list[dict[str, Any]]] = {}
        for meta in get_liquid_universe()[: self.universe_scan_limit]:
            bars = self.fetch_execution_bars(meta.symbol, trade_date, days=30)
            if bars:
                bars_map[meta.symbol] = bars
        return bars_map

    def fetch_adjusted_df(self, symbol: str, trade_date: str, days: int = 300) -> pd.DataFrame:
        return self.fetch_ohlcv_df(symbol, trade_date, days=min(days, 30))

    def fetch_nifty_df(self, trade_date: str, days: int = 30) -> pd.DataFrame | None:
        return mock_nifty50_df(trade_date, days=days)

    def fetch_fii_dii(self, trade_date: date) -> dict[str, Any]:
        return mock_fii_dii(trade_date)

    def fetch_news(self, symbol: str, company_name: str, trade_date: str) -> list[dict[str, Any]]:
        return mock_news_for_ticker(symbol, trade_date)

    def fetch_corporate_actions(self, symbol: str) -> list[dict[str, Any]]:
        return []

    def check_events(self, symbol: str, trade_date: str, window_days: int) -> EventCheckResult:
        return mock_event_check(symbol)

    def check_restriction(self, symbol: str, trade_date: str, *, include_series: bool = False) -> str:
        return "CLEAR"

    def get_restriction_diagnostic(self, symbol: str, trade_date: str, *, include_series: bool = False) -> dict[str, Any]:
        return {"source": "mock_runtime", "error": None, "series": get_ticker_meta(symbol).series}

    def build_graph(self, ledger: Any, daily_cost_ref: list[float], trade_date: str) -> MockTickerGraph:
        return MockTickerGraph()

    def macro_extras(self) -> dict[str, Any]:
        return {"is_mock": True}
