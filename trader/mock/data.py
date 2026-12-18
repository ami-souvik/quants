"""
Purpose: Deterministic mock market data, macro, news, and event fixtures.
Reads: none.
Writes: none.
Called by: trader/mock/provider.py
Docs: docs/MOCK_E2E_GUIDE.md
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from trader.discovery.calendar import EventCheckResult

_BASE_PRICES: dict[str, float] = {
    "RELIANCE": 2850.0,
    "TCS": 3820.0,
    "HDFCBANK": 1680.0,
    "INFY": 1540.0,
    "ICICIBANK": 1240.0,
    "DIXON": 14200.0,
    "BEL": 295.0,
    "TRENT": 5400.0,
    "HAL": 4300.0,
    "ITC": 460.0,
}


def mock_ohlcv_df(symbol: str, trade_date_str: str, days: int = 30) -> pd.DataFrame:
    """Generate deterministic OHLCV bars ending on `trade_date_str`."""
    base = _BASE_PRICES.get(symbol.upper(), 1000.0)
    end_dt = date.fromisoformat(trade_date_str)
    rows: list[dict[str, Any]] = []

    dates: list[date] = []
    cur = end_dt
    while len(dates) < days:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= timedelta(days=1)
    dates.reverse()

    is_breakout = symbol.upper() in ("DIXON", "BEL", "TCS", "HAL")
    for idx, d in enumerate(dates):
        drift = 1.0 + (idx * 0.004 if is_breakout else idx * 0.001)
        o = round(base * drift, 2)
        h = round(o * 1.016, 2)
        l_val = round(o * 0.988, 2)
        c = round(o * (1.012 if (is_breakout and idx == len(dates) - 1) else 1.004), 2)
        vol = 950_000 if (is_breakout and idx == len(dates) - 1) else 320_000
        rows.append({
            "date": d.isoformat(),
            "open": o,
            "high": h,
            "low": l_val,
            "close": c,
            "volume": vol,
        })
    return pd.DataFrame(rows)


def mock_nifty50_df(trade_date_str: str, days: int = 30) -> pd.DataFrame:
    return mock_ohlcv_df("NIFTY50", trade_date_str, days=days).assign(
        close=lambda df: df["close"] * 24.0
    )


def mock_fii_dii(trade_date: date) -> dict[str, Any]:
    return {
        "fii_net_buy_cr": 1420.5,
        "dii_net_buy_cr": 980.2,
        "date": trade_date.isoformat(),
        "source": "mock_data",
    }


def mock_news_for_ticker(symbol: str, trade_date_str: str) -> list[dict[str, Any]]:
    return [
        {
            "title": f"{symbol} wins major order win and reports strong quarterly results",
            "url": f"https://example.com/mock-news/{symbol.lower()}",
            "published_at": f"{trade_date_str}T09:00:00+05:30",
            "source": "MockWire",
        }
    ]


def mock_event_check(symbol: str) -> EventCheckResult:
    return EventCheckResult(
        calendar_readable=True,
        has_upcoming_event=False,
        events_found=[],
        source="mock",
    )
