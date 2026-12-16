"""
Purpose: LiveRuntime wrapper for production/paper runs (selected at root when IS_MOCK=false).
Reads: market_data, news, fii_dii, corporate_actions, restrictions, calendar, graph.
Writes: none.
Called by: trader/orchestration/runner.py, trader/pre_market.py
Docs: docs/02-architecture.md
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from trader.discovery.calendar import EventCheckResult, check_corporate_events, is_nse_holiday
from trader.ingestion.corporate_actions import fetch_corporate_actions
from trader.ingestion.fii_dii import fetch_fii_dii_flows
from trader.ingestion.market_data import fetch_eod_ohlcv, fetch_nifty50_index
from trader.ingestion.news import fetch_news_for_ticker
from trader.ingestion.restrictions import check_restriction_status
from trader.orchestration.graph import build_ticker_graph

logger = logging.getLogger(__name__)


class LiveRuntime:
    """Default runtime connecting to real market feeds, calendars, and LLM agents."""

    skip_holiday_checks: bool = False
    universe_scan_limit: int = 30

    def is_holiday(self, trade_date: str) -> bool:
        return is_nse_holiday(trade_date)

    def fetch_ohlcv_df(self, symbol: str, trade_date: str, days: int = 30) -> pd.DataFrame:
        return fetch_eod_ohlcv(symbol, days=days)

    def fetch_nifty_df(self, trade_date: str, days: int = 30) -> pd.DataFrame | None:
        return fetch_nifty50_index(days=days)

    def fetch_fii_dii(self, trade_date: date) -> dict[str, Any]:
        return fetch_fii_dii_flows(trade_date)

    def fetch_news(self, symbol: str, company_name: str, trade_date: str) -> list[dict[str, Any]]:
        return fetch_news_for_ticker(
            ticker=symbol,
            company_name=company_name,
            agent_name="news_sentiment",
            hours_back=24,
        )

    def fetch_corporate_actions(self, symbol: str) -> list[dict[str, Any]]:
        return fetch_corporate_actions(symbol, days_window=7)

    def check_events(self, symbol: str, trade_date: str, window_days: int) -> EventCheckResult:
        return check_corporate_events(symbol, trade_date, window_days)

    def check_restriction(self, symbol: str, trade_date: str) -> str:
        return check_restriction_status(symbol, trade_date)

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
