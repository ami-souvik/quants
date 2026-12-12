"""
Deterministic mock data & mock LLM outputs for end-to-end testing (IS_MOCK=true).

Used when IS_MOCK=true so the full 6-step post-close pipeline, Postgres
persistence, Slack alerts (if enabled), and Next.js dashboard can be exercised
end-to-end with zero network or LLM API calls.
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

    # Generate `days` weekday bars ending on end_dt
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
        l = round(o * 0.988, 2)
        c = round(o * (1.012 if (is_breakout and idx == len(dates) - 1) else 1.004), 2)
        vol = 950_000 if (is_breakout and idx == len(dates) - 1) else 320_000
        rows.append({
            "date": d.isoformat(),
            "open": o,
            "high": h,
            "low": l,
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
    return EventCheckResult(calendar_readable=True, has_upcoming_event=False)


class MockTickerGraph:
    """Drop-in replacement for the compiled LangGraph when IS_MOCK=true."""

    def invoke(self, state: dict[str, Any]) -> dict[str, Any]:
        ticker = state["ticker"]
        close = float(state.get("market_data", {}).get("close_price", 1000.0))
        is_strong = ticker in ("DIXON", "BEL", "TCS", "HAL", "RELIANCE")

        news_out = {
            "ticker": ticker,
            "sentiment_score": 0.82 if is_strong else 0.55,
            "sentiment_label": "BULLISH" if is_strong else "NEUTRAL",
            "key_events": [f"[MOCK] {ticker} order win & volume breakout"],
            "news_window": "AFTER_CLOSE",
            "data_quality": "HIGH",
            "confidence": 0.85,
            "reasoning": f"[MOCK] Positive news flow for {ticker}.",
        }
        tech_out = {
            "ticker": ticker,
            "technical_signal": "BUY" if is_strong else "HOLD",
            "trend": "UPTREND" if is_strong else "RANGING",
            "momentum": "NEUTRAL",
            "suggested_stop_loss_pct": 4.5,
            "suggested_target_pct": 11.0,
            "volume_signal": "ABOVE_AVG" if is_strong else "AVERAGE",
            "confidence": 0.80,
            "reasoning": f"[MOCK] Breakout above 20D high on strong volume for {ticker}.",
        }
        fund_out = {
            "ticker": ticker,
            "fundamental_bias": "BULLISH" if is_strong else "NEUTRAL",
            "valuation": "FAIR",
            "institutional_flow": "FII_BUYING",
            "macro_tailwind": True,
            "red_flags": [],
            "data_staleness_days": 0,
            "confidence": 0.78,
            "reasoning": f"[MOCK] Healthy ROE and balance sheet for {ticker}.",
        }
        bb_out = {
            "ticker": ticker,
            "bull_thesis": [f"[MOCK] {ticker} breakout + institutional accumulation."],
            "bear_thesis": [f"[MOCK] Valuation near sector median."],
            "debate_winner": "BULL" if is_strong else "DRAW",
            "conviction_delta": 0.35 if is_strong else 0.05,
            "key_risk": "Broad market pullback",
            "confidence": 0.80,
        }
        score_val = 4.25 if is_strong else 2.85
        scorecard_out = {
            "ticker": ticker,
            "business_quality": {"score": 4.5 if is_strong else 3.0, "reason": "[MOCK] Strong market position."},
            "growth": {"score": 4.5 if is_strong else 3.0, "reason": "[MOCK] Steady earnings growth."},
            "balance_sheet": {"score": 4.0 if is_strong else 3.0, "reason": "[MOCK] Low leverage."},
            "valuation": {"score": 3.5 if is_strong else 2.5, "reason": "[MOCK] Reasonable multiple."},
            "technical_setup": {"score": 4.5 if is_strong else 2.5, "reason": "[MOCK] 20D breakout."},
            "catalyst_context": {"score": 4.5 if is_strong else 3.0, "reason": "[MOCK] Order win + FII buying."},
            "thesis": [
                {
                    "claim": f"[MOCK] {ticker} broke out on 3x volume following an order win.",
                    "source_url": f"https://example.com/mock-news/{ticker.lower()}",
                    "as_of_date": "2026-06-02",
                }
            ],
            "risks": ["[MOCK] Broad market risk-off"],
            "invalidation": ["[MOCK] Close below swing low"],
            "weighted_total": score_val,
            "label": "Strong interest" if is_strong else "Avoid for now",
        }
        pm_out = {
            "ticker": ticker,
            "decision": "BUY" if is_strong else "HOLD",
            "decision_rationale": "",
            "quantity_shares": 10 if is_strong else 0,
            "estimated_trade_value_inr": round(close * 10, 2) if is_strong else 0.0,
            "product_type": "CNC",
            "horizon_days": 10,
            "target_price": round(close * 1.12, 2) if is_strong else 0.0,
            "stop_loss_price": round(close * 0.95, 2) if is_strong else 0.0,
            "confidence": 0.82 if is_strong else 0.45,
            "primary_thesis": f"[MOCK] {ticker} momentum breakout with institutional flow.",
            "kill_conditions": ["Close below stop"],
            "agent_agreement": "HIGH" if is_strong else "LOW",
            "estimated_cost_bps": 28.0,
            "risk_reward_ratio": 2.4 if is_strong else 0.0,
        }

        return {
            **state,
            "news_output": news_out,
            "technical_output": tech_out,
            "fundamentals_output": fund_out,
            "bull_bear_output": bb_out,
            "scorecard_output": scorecard_out,
            "pm_output": pm_out,
            "pm_samples": ["BUY", "BUY", "BUY"] if is_strong else ["HOLD", "HOLD", "HOLD"],
            "tokens_used": {
                "news_sentiment": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
                "technical": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
                "fundamentals": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
                "bull_bear": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
                "scorecard": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
                "portfolio_manager": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "model": "mock"},
            },
            "errors": [],
        }
