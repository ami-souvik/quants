"""
Tests for cached yfinance fundamentals ingestion, upgraded news matching/caching/fallback,
and PortfolioManagerAgent receiving current close_price.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from trader.ingestion.cache import Cache
from trader.ingestion.fundamentals import (
    C_FUND,
    fetch_fundamentals,
    parse_yfinance_fundamentals,
)
from trader.ingestion.news import (
    C as NEWS_CACHE,
    C_FEED,
    _generate_company_aliases,
    _matches_ticker,
    fetch_news_for_ticker,
    fetch_sector_news,
)


class TestFundamentalsIngestion:
    def test_parse_yfinance_fundamentals_normalizes_units(self):
        info = {
            "trailingPE": 22.456,
            "priceToBook": 3.18,
            "returnOnEquity": 0.185,      # -> 18.5%
            "debtToEquity": 45.2,         # -> 0.45x
            "revenueGrowth": 0.123,       # -> 12.3%
            "heldPercentInsiders": 0.372, # -> 37.2%
            "marketCap": 250_000_000_000, # -> 25000 Cr
        }
        parsed = parse_yfinance_fundamentals(info, fetched_date="2026-12-15", trade_date="2026-12-19")
        assert parsed["source"] == "yfinance"
        assert parsed["pe_ratio"] == 22.46
        assert parsed["pb_ratio"] == 3.18
        assert parsed["roe"] == 18.5
        assert parsed["debt_equity"] == 0.45
        assert parsed["revenue_growth_yoy"] == 12.3
        assert parsed["promoter_holding_pct"] == 37.2
        assert parsed["market_cap_cr"] == 25000.0
        assert parsed["data_staleness_days"] == 4

    def test_parse_yfinance_empty_returns_empty_dict(self):
        assert parse_yfinance_fundamentals({}) == {}
        assert parse_yfinance_fundamentals(None) == {}
        assert parse_yfinance_fundamentals({"longName": "No Ratios Ltd"}) == {}

    def test_fetch_fundamentals_caches_and_recomputes_staleness(self):
        fake_ticker = MagicMock()
        fake_ticker.info = {"trailingPE": 18.0, "returnOnEquity": 0.21}
        store: dict = {}

        with patch.object(C_FUND, "_get", side_effect=lambda k: store.get(k)), \
             patch.object(C_FUND, "_set", side_effect=lambda k, v: store.__setitem__(k, v)), \
             patch("yfinance.Ticker", return_value=fake_ticker) as mock_yf:
            r1 = fetch_fundamentals("APOLLOTYRE.NS", trade_date="2026-12-19")
            r2 = fetch_fundamentals("APOLLOTYRE", trade_date="2026-12-22")

        assert mock_yf.call_count == 1
        assert r1["pe_ratio"] == 18.0
        assert r2["roe"] == 21.0
        assert r2["data_staleness_days"] >= 0

    def test_fetch_fundamentals_swallows_network_errors(self):
        with patch.object(C_FUND, "_get", return_value=None), \
             patch("yfinance.Ticker", side_effect=RuntimeError("offline")):
            assert fetch_fundamentals("MRF", trade_date="2026-12-19") == {}


class TestNewsUpgrades:
    def test_auto_normalized_aliases_match_non_nifty15_companies(self):
        aliases = _generate_company_aliases("APOLLOTYRE", "Apollo Tyres Limited")
        assert "Apollo Tyres" in aliases
        assert _matches_ticker({"title": "Apollo Tyres expands Chennai plant", "summary": ""}, "APOLLOTYRE", "Apollo Tyres Limited")

        bkt_aliases = _generate_company_aliases("BALKRISIND", "Balkrishna Industries Limited")
        assert "Balkrishna Industries" in bkt_aliases
        assert _matches_ticker({"title": "Balkrishna Industries posts strong export volumes", "summary": ""}, "BALKRISIND", "Balkrishna Industries Limited")

    def test_short_ticker_uses_word_boundary(self):
        # 'LT' must NOT match inside 'result', 'OIL' must NOT match inside 'boiled'
        assert not _matches_ticker({"title": "Q4 result beats estimates", "summary": ""}, "LT", "Larsen & Toubro")
        assert _matches_ticker({"title": "LT wins metro rail order worth Rs 2,500 cr", "summary": ""}, "LT", "Larsen & Toubro")
        assert not _matches_ticker({"title": "Boiled rice prices cool in India", "summary": ""}, "OIL", "Oil India Limited")

    def test_per_feed_cache_avoids_refetch_across_tickers(self):
        pub = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
        fake_feed = SimpleNamespace(
            bozo=False,
            bozo_exception=None,
            entries=[
                {"title": "Apollo Tyres Q3 demand surges", "link": "https://a", "published_parsed": pub.timetuple(), "summary": "Strong OEM orders."},
                {"title": "CEAT reports margin expansion", "link": "https://b", "published_parsed": pub.timetuple(), "summary": "Lower rubber costs."},
            ],
        )
        feed_store: dict = {}
        news_store: dict = {}
        with patch.object(C_FEED, "_get", side_effect=lambda k: feed_store.get(k)), \
             patch.object(C_FEED, "_set", side_effect=lambda k, v: feed_store.__setitem__(k, v)), \
             patch.object(NEWS_CACHE, "_get", side_effect=lambda k: news_store.get(k)), \
             patch.object(NEWS_CACHE, "_set", side_effect=lambda k, v: news_store.__setitem__(k, v)), \
             patch("trader.ingestion.news.feedparser.parse", return_value=fake_feed) as mock_parse:
            apollo = fetch_news_for_ticker(
                "APOLLOTYRE", "Apollo Tyres Limited", "news_sentiment",
                hours_back=72, trade_date="2026-12-19", use_google_fallback=False,
            )
            ceat = fetch_news_for_ticker(
                "CEAT", "CEAT Limited", "news_sentiment",
                hours_back=72, trade_date="2026-12-19", use_google_fallback=False,
            )

        # 10 feeds assigned to news_sentiment — fetched ONCE total, NOT 20 times
        assert mock_parse.call_count == 10
        assert len(apollo) == 1 and "Apollo Tyres" in apollo[0]["title"]
        assert "age_hours" in apollo[0]
        assert len(ceat) == 1 and "CEAT" in ceat[0]["title"]

    def test_google_news_fallback_used_only_when_primary_empty(self):
        pub = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        empty_feed = SimpleNamespace(bozo=False, bozo_exception=None, entries=[])
        google_feed = SimpleNamespace(
            bozo=False,
            bozo_exception=None,
            entries=[
                {"title": "Apollo Tyres gains 4% on natural rubber dip", "link": "https://g", "published_parsed": pub.timetuple(), "summary": "Tyre stocks rally."},
            ],
        )

        def fake_parse(url, **kwargs):
            return google_feed if "news.google.com" in url else empty_feed

        with patch.object(C_FEED, "_get", return_value=None), \
             patch.object(C_FEED, "_set"), \
             patch.object(NEWS_CACHE, "_get", return_value=None), \
             patch.object(NEWS_CACHE, "_set"), \
             patch("trader.ingestion.news.feedparser.parse", side_effect=fake_parse):
            arts = fetch_news_for_ticker(
                "APOLLOTYRE", "Apollo Tyres Limited", "news_sentiment",
                hours_back=72, trade_date="2026-12-19", use_google_fallback=True,
            )

        assert len(arts) == 1
        assert arts[0]["source"] == "google_news_rss"

    def test_fetch_sector_news_returns_macro_headlines(self):
        pub = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
        fake_feed = SimpleNamespace(
            bozo=False,
            bozo_exception=None,
            entries=[
                {"title": "RBI keeps liquidity surplus steady", "link": "https://m", "published_parsed": pub.timetuple(), "summary": "Banking update."},
            ],
        )
        with patch.object(C_FEED, "_get", return_value=None), \
             patch.object(C_FEED, "_set"), \
             patch("trader.ingestion.news.feedparser.parse", return_value=fake_feed):
            arts = fetch_sector_news("Banking", hours_back=72, trade_date="2026-12-19", limit=3)
        assert len(arts) == 1
        assert "RBI" in arts[0]["title"]


class TestPortfolioManagerReceivesPrice:
    def test_pm_prompt_includes_current_close_price(self):
        from trader.agents.portfolio_manager import PortfolioManagerAgent

        pm = PortfolioManagerAgent()
        captured_prompts: list[str] = []

        def fake_call(user_message, **kwargs):
            captured_prompts.append(user_message)
            from trader.agents.models import PMDecision, TokenUsage
            dec = PMDecision(
                ticker="APOLLOTYRE",
                decision="HOLD",
                quantity_shares=0,
                estimated_trade_value_inr=0.0,
                product_type="CNC",
                horizon_days=5,
                target_price=0.0,
                stop_loss_price=0.0,
                confidence=0.65,
                primary_thesis="Test",
                kill_conditions=[],
                agent_agreement="MEDIUM",
                estimated_cost_bps=28.0,
                risk_reward_ratio=0.0,
            )
            return dec.model_dump_json(), TokenUsage(agent="portfolio_manager", model="mock")

        with patch.object(pm, "_call_model", side_effect=fake_call):
            pm.run(
                ticker="APOLLOTYRE",
                news_agent_output={},
                technical_agent_output={},
                fundamentals_agent_output={},
                bull_bear_output={},
                cash_available=500_000.0,
                open_positions_count=1,
                position_qty=0,
                avg_price=0.0,
                days_held=0,
                drawdown_pct=0.0,
                nav=1_000_000.0,
                max_position_value=150_000.0,
                is_restricted=False,
                close_price=512.75,
                pct_change_1d=3.4,
            )

        assert captured_prompts
        assert "₹512.75" in captured_prompts[0]
        assert "+3.40%" in captured_prompts[0]
