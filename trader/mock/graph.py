"""
Purpose: Mock LangGraph ticker pipeline returning deterministic agent & scorecard JSON.
Reads: TickerState dict.
Writes: none.
Called by: trader/mock/provider.py
Docs: docs/MOCK_E2E_GUIDE.md
"""
from __future__ import annotations

from typing import Any


class MockTickerGraph:
    """Drop-in replacement for the compiled LangGraph in mock mode."""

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
            "bear_thesis": ["[MOCK] Valuation near sector median."],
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
            "pm_sample_details": [
                {"decision": "BUY" if is_strong else "HOLD", "confidence": pm_out["confidence"]}
                for _ in range(3)
            ],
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
