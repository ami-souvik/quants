"""
End-to-end test for the 6-step post-close orchestrator in trader/orchestration/runner.py.
"""
from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pandas as pd

from trader.orchestration.runner import run_daily


def _sample_ohlcv_df(base_price: float = 1000.0, days: int = 25, last_low: float | None = None) -> pd.DataFrame:
    rows = []
    for i in range(days):
        o = base_price + i * 2.0
        h = o + 15.0
        l = (last_low if (i == days - 1 and last_low is not None) else o - 10.0)
        c = o + 5.0
        rows.append({
            "date": f"2026-05-{i+1:02d}" if i < 25 else "2026-06-02",
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": 200_000 if i < days - 1 else 600_000,
        })
    rows[-1]["date"] = "2026-06-02"
    return pd.DataFrame(rows)


def test_run_daily_executes_all_6_steps(monkeypatch):
    monkeypatch.setenv("IS_MOCK", "false")
    monkeypatch.setenv("BHAVCOPY_ENABLED", "false")
    from trader.config.settings import get_settings
    get_settings.cache_clear()
    queued_order = {
        "id": 1,
        "created_date": "2026-06-01",
        "symbol": "TCS",
        "qty": 10,
        "entry_low": 990.0,
        "entry_high": 1060.0,
        "stop": 950.0,
        "target1": 1200.0,
        "target2": 1280.0,
        "horizon_days": 10,
        "sector": "IT",
        "thesis_summary": "Order win",
        "score": 4.2,
    }
    open_pos_item = {
        "ticker": "INFY",
        "qty": 10,
        "avg_price": 1000.0,
        "entry_date": "2026-05-25",
        "days_held": 1,
        "stop_loss_price": 960.0,
        "target_price": 1150.0,
        "horizon_days": 10,
        "sector": "IT",
        "current_price": 1000.0,
    }

    def fake_ohlcv(sym: str, days: int = 30):
        if sym == "INFY":
            # Stop hit on last bar (low=940 <= 960)
            return _sample_ohlcv_df(1000.0, days=22, last_low=940.0)
        return _sample_ohlcv_df(1000.0, days=22)

    fake_graph = MagicMock()
    fake_graph.invoke.side_effect = lambda st: {
        **st,
        "news_output": {"sentiment_label": "BULLISH", "confidence": 0.8},
        "technical_output": {"technical_signal": "BUY", "confidence": 0.8},
        "fundamentals_output": {"fundamental_bias": "BULLISH", "confidence": 0.8},
        "bull_bear_output": {"debate_winner": "BULL", "confidence": 0.8},
        "scorecard_output": {"weighted_total": 4.2, "label": "Strong interest", "thesis": [], "risks": []},
        "pm_output": {"decision": "BUY", "stop_loss_price": 970.0, "target_price": 1180.0, "horizon_days": 10, "primary_thesis": "Breakout", "kill_conditions": []},
        "pm_samples": ["BUY", "BUY", "BUY"],
        "tokens_used": {"scorecard": {"cost_usd": 0.01}},
        "errors": [],
    }

    sent_alerts = []

    from trader.discovery.calendar import EventCheckResult
    patches = [
        patch("trader.orchestration.runner._log_llm_backends"),
        patch("trader.orchestration.runner._check_ollama_if_needed"),
        patch("trader.orchestration.runner.postgres.daily_run_already_completed", return_value=False),
        patch("trader.orchestration.runner.postgres.get_profile", return_value=None),
        patch("trader.orchestration.runner.postgres.get_rule_overrides", return_value={}),
        patch("trader.orchestration.runner.postgres.get_lessons", return_value=[]),
        patch("trader.orchestration.runner.postgres.get_nav_history", return_value=[]),
        patch("trader.orchestration.runner.postgres.get_latest_nav_before", return_value={"cash_inr": 900_000.0, "nav_inr": 910_000.0, "peak_nav_inr": 910_000.0}),
        patch("trader.orchestration.runner.postgres.get_open_positions", return_value=[open_pos_item]),
        patch("trader.orchestration.runner.postgres.get_pending_orders", return_value=[queued_order]),
        patch("trader.orchestration.runner.postgres.put_position"),
        patch("trader.orchestration.runner.postgres.put_pending_order"),
        patch("trader.orchestration.runner._persist_precomputed_metrics"),
        patch("trader.orchestration.runtime.fetch_nifty50_index", return_value=_sample_ohlcv_df(24000.0, 10)),
        patch("trader.orchestration.runtime.fetch_fii_dii_flows", return_value={"fii_net_buy_cr": 1000.0, "dii_net_buy_cr": 500.0}),
        patch("trader.orchestration.runtime.fetch_eod_ohlcv", side_effect=fake_ohlcv),
        patch("trader.orchestration.runtime.fetch_news_for_ticker", return_value=[]),
        patch("trader.orchestration.runtime.fetch_corporate_actions", return_value=[]),
        patch("trader.orchestration.runtime.check_corporate_events", return_value=EventCheckResult(calendar_readable=True, has_upcoming_event=False)),
        patch("trader.orchestration.runtime.check_restriction_status", return_value="CLEAR"),
        patch("trader.orchestration.runtime.build_ticker_graph", return_value=fake_graph),
        patch("trader.orchestration.steps.publish.send_batch", side_effect=lambda evs, **_kw: sent_alerts.extend(evs) or len(evs)),
        patch("trader.orchestration.steps.publish.send", side_effect=lambda ev, **_kw: sent_alerts.append(ev) or True),
        patch("trader.orchestration.runner.send", side_effect=lambda ev, **_kw: sent_alerts.append(ev) or True),
        patch("trader.storage.report.build_report", return_value={}),
        patch("trader.storage.report.persist_report"),
    ]

    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        mock_upd_order = stack.enter_context(patch("trader.orchestration.runner.postgres.update_pending_order_status"))
        mock_put_trade = stack.enter_context(patch("trader.orchestration.runner.postgres.put_trade"))
        mock_put_res = stack.enter_context(patch("trader.orchestration.runner.postgres.put_research_report"))
        mock_put_gate = stack.enter_context(patch("trader.orchestration.runner.postgres.put_gate_result"))
        mock_put_wl = stack.enter_context(patch("trader.orchestration.runner.postgres.put_watchlist_entry"))
        mock_put_nav = stack.enter_context(patch("trader.orchestration.runner.postgres.put_nav"))

        res = run_daily("2026-06-02")

    assert res["completed_at"] is not None
    # Step 1: queued TCS order filled at open
    mock_upd_order.assert_called_once()
    assert mock_upd_order.call_args[0][1] == "FILLED"
    # Step 1 (BUY) + Step 2 (STOP_HIT on INFY) => 2 trades persisted
    assert mock_put_trade.call_count == 2
    # Step 4 & 5: research, gate, watchlist, NAV persisted
    assert mock_put_res.called
    assert mock_put_gate.called
    assert mock_put_wl.called
    assert mock_put_nav.called
    # Step 6: FILL_BUY, STOP_HIT, and DIGEST_POST_CLOSE alerts sent
    kinds = {a.kind for a in sent_alerts}
    assert {"FILL_BUY", "STOP_HIT", "DIGEST_POST_CLOSE"} <= kinds


def test_restriction_unknown_fails_closed(monkeypatch):
    monkeypatch.setenv("IS_MOCK", "false")
    from trader.config.settings import get_settings
    get_settings.cache_clear()
    from trader.ingestion import restrictions
    restrictions._DAILY_CACHE.clear()
    status = restrictions.check_restriction_status("TCS", "2026-06-02", fetch_fn=lambda: None)
    assert status == "UNKNOWN"
    restrictions._DAILY_CACHE.clear()
    get_settings.cache_clear()


def test_is_mock_mode_runs_without_network_or_llm(monkeypatch):
    monkeypatch.setenv("IS_MOCK", "true")
    monkeypatch.setenv("DRY_RUN", "true")
    from trader.config.settings import get_settings
    get_settings.cache_clear()

    patches = [
        patch("trader.orchestration.runner.postgres.daily_run_already_completed", return_value=False),
        patch("trader.orchestration.runner.postgres.get_profile", return_value=None),
        patch("trader.orchestration.runner.postgres.get_rule_overrides", return_value={}),
        patch("trader.orchestration.runner.postgres.get_lessons", return_value=[]),
        patch("trader.orchestration.runner.postgres.get_latest_nav_before", return_value=None),
        patch("trader.orchestration.runner.postgres.get_pending_orders", return_value=[]),
        patch("trader.orchestration.runner.send", return_value=True),
        patch("trader.storage.report.persist_report"),
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        res = run_daily("2026-06-02")

    assert res["completed_at"] is not None
    assert len(res["tickers"]) > 0
    assert res["total_cost_usd"] == 0.0
    get_settings.cache_clear()
