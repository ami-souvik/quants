"""
Phase 3 tests: Slack alert formatting, dedupe, roll-up, holiday filtering,
failure resilience, ledger property checks, and autopilot kill switch.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from trader.alerts.slack import AlertEvent, build_message, send, send_batch
from trader.autopilot.gate import evaluate_autopilot_gate
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.discovery.calendar import EventCheckResult
from trader.ledger.exits import evaluate_exit_bars, execute_exit
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.levels.calculator import LevelsResult


class TestSlackAlerts:
    @pytest.mark.parametrize(
        "kind,severity,symbol,payload",
        [
            ("FILL_BUY", "ACTION", "TCS", {"qty": 10, "fill_price": 3800, "entry_low": 3780, "entry_high": 3820, "stop": 3650, "target1": 4100, "score": 4.2, "thesis": "Order win"}),
            ("STOP_HIT", "ACTION", "INFY", {"exit_price": 1450, "realised_pnl_inr": -2500, "r_multiple": -1.0, "days_held": 3, "gapped": True}),
            ("TARGET_HIT", "ACTION", "RELIANCE", {"exit_price": 3000, "realised_pnl_inr": 5000, "r_multiple": 2.1, "days_held": 4, "gapped": False}),
            ("TIME_EXIT", "ACTION", "ITC", {"exit_price": 450, "realised_pnl_inr": 200, "r_multiple": 0.2, "days_held": 15}),
            ("ORDER_EXPIRED", "INFO", "LT", {"reason": "gap above zone"}),
            ("CIRCUIT_BREAKER", "URGENT", "", {"breaker": "DRAWDOWN", "detail": "10.2%"}),
            ("WEEKLY_LOSS_BRAKE", "URGENT", "", {"weekly_return_pct": -3.4}),
            ("RUN_FAILED", "URGENT", "", {"job": "post_close", "error": "timeout"}),
            ("DATA_STALE", "URGENT", "", {"feed": "yfinance", "age": "2d"}),
            ("DIGEST_PRE_MARKET", "INFO", "", {"queued_count": 2, "watchlist_count": 6, "summary": "Queued: TCS, INFY"}),
            ("DIGEST_POST_CLOSE", "INFO", "", {"nav_inr": 1015000, "daily_return_pct": 0.5, "cumulative_return_pct": 1.5, "drawdown_pct": 0.0, "open_positions": 2, "near_stop": "none"}),
            ("WEEKLY_REVIEW", "INFO", "", {"closed_trades": 12, "hit_rate_pct": 58.3, "pending_proposals": 1}),
        ],
    )
    def test_message_formatting_starts_with_paper_and_date(self, kind, severity, symbol, payload):
        ev = AlertEvent(kind=kind, severity=severity, run_date="2026-06-02", symbol=symbol, payload=payload)
        msg = build_message(ev, dashboard_base_url="https://quants.example.com")
        assert msg["text"].startswith("PAPER · 2026-06-02")
        assert kind in msg["text"]
        assert "hooks.slack.com" not in msg["text"]

    def test_dedupe_prevents_duplicate_send(self, monkeypatch):
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        sent = []
        ev = AlertEvent(kind="FILL_BUY", severity="ACTION", run_date="2026-06-02", symbol="TCS", payload={"qty": 10, "fill_price": 3800})
        with patch("trader.alerts.slack.postgres.insert_alert", side_effect=[True, False]), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            ok1 = send(ev, post_fn=lambda url, p: sent.append(p))
            ok2 = send(ev, post_fn=lambda url, p: sent.append(p))

        assert ok1 is True
        assert ok2 is False
        assert len(sent) == 1
        get_settings.cache_clear()

    def test_failing_webhook_does_not_raise(self, monkeypatch):
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        def boom(url, payload):
            raise RuntimeError("Slack 503")

        ev = AlertEvent(kind="RUN_FAILED", severity="URGENT", run_date="2026-06-02", payload={"error": "test"})
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            ok = send(ev, post_fn=boom)
        assert ok is False
        get_settings.cache_clear()

    def test_batch_rollup_over_8_alerts(self, monkeypatch):
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        sent = []
        events = [
            AlertEvent(kind="ORDER_EXPIRED", severity="INFO", run_date="2026-06-02", symbol=f"SYM{i}")
            for i in range(10)
        ]
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            count = send_batch(events, post_fn=lambda url, p: sent.append(p))

        # 5 individual + 1 roll-up = 6
        assert count == 6
        assert len(sent) == 6
        assert "ROLLUP_ALERTS" in sent[-1]["text"]
        get_settings.cache_clear()

    def test_holiday_blocks_digest_but_allows_run_failed(self, monkeypatch):
        monkeypatch.setenv("IS_MOCK", "false")
        monkeypatch.setenv("SLACK_ALERTS_ENABLED", "true")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
        from trader.config.settings import get_settings
        get_settings.cache_clear()

        sent = []
        # 2026-01-26 is Republic Day (NSE holiday)
        digest = AlertEvent(kind="DIGEST_POST_CLOSE", severity="INFO", run_date="2026-01-26")
        failed = AlertEvent(kind="RUN_FAILED", severity="URGENT", run_date="2026-01-26", payload={"error": "feed down"})
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            assert send(digest, post_fn=lambda u, p: sent.append(p)) is False
            assert send(failed, post_fn=lambda u, p: sent.append(p)) is True
        assert len(sent) == 1

        # When MockRuntime.is_holiday is used, holiday check is ignored and digest sends
        from trader.mock import MockRuntime
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            assert send(digest, post_fn=lambda u, p: sent.append(p), is_holiday_fn=MockRuntime().is_holiday) is True
        assert len(sent) == 2

        # WEEKLY_REVIEW runs on Saturdays (non-trading days), so it must bypass the holiday filter
        weekly = AlertEvent(kind="WEEKLY_REVIEW", severity="INFO", run_date="2026-12-19", payload={"closed_trades": 0, "hit_rate_pct": 0.0, "pending_proposals": 0})
        with patch("trader.alerts.slack.postgres.insert_alert", return_value=True), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            assert send(weekly, post_fn=lambda u, p: sent.append(p)) is True
        assert len(sent) == 3
        get_settings.cache_clear()


class TestLedgerPropertiesAndKillSwitch:
    def test_kill_switch_stops_entries_while_exits_work(self):
        rules = get_effective_rules(InvestorProfile(autopilot_enabled=False))
        levels = LevelsResult(
            entry_low=990, entry_high=1000, stop_loss=950, stop_distance_pct=5.0,
            target1=1120, target2=1180, gross_rr=2.4, net_rr=2.2, qty=20,
            position_value_inr=20_000, sizing_note="risk_rule",
        )
        gate = evaluate_autopilot_gate(
            symbol="TCS", sector="IT", run_date="2026-06-02", rules=rules,
            levels=levels, scorecard_total=4.5, pm_samples=["BUY", "BUY", "BUY"],
            news_output={"sentiment_label": "BULLISH"},
            technical_output={"technical_signal": "BUY"},
            fundamentals_output={"fundamental_bias": "BULLISH"},
            bull_bear_output={"debate_winner": "BULL"},
            nav_inr=1_000_000, cash_inr=1_000_000, open_positions_count=0,
            circuit_breaker_buy_blocked=False, avg_traded_value_cr=50.0,
            event_check=EventCheckResult(True, False),
        )
        assert gate.outcome == "SKIPPED"
        assert "G1" in gate.failing_rules

        # Existing position still exits deterministically
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        pos = Position(
            ticker="INFY", sector="IT", qty=10, avg_price=1000.0,
            entry_date="2026-06-01", days_held=0, stop_loss_price=950.0,
            target_price=1100.0, horizon_days=5, current_price=1000.0,
        )
        ledger.positions["INFY"] = pos
        trig = evaluate_exit_bars(pos, [{"date": "2026-06-02", "open": 1000, "high": 1010, "low": 940, "close": 960}])
        assert trig is not None
        fill = execute_exit(ledger, pos, trig)
        assert fill is not None
        assert ledger.cash_inr >= 0


def test_alert_kinds_emitted_from_expected_modules():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    expected = {
        "FILL_BUY": root / "orchestration" / "steps" / "settle_orders.py",
        "ORDER_EXPIRED": root / "orchestration" / "steps" / "settle_orders.py",
        "STOP_HIT": root / "orchestration" / "steps" / "exits_step.py",
        "TARGET_HIT": root / "orchestration" / "steps" / "exits_step.py",
        "TIME_EXIT": root / "orchestration" / "steps" / "exits_step.py",
        "CIRCUIT_BREAKER": root / "orchestration" / "steps" / "mark.py",
        "WEEKLY_LOSS_BRAKE": root / "orchestration" / "steps" / "mark.py",
        "DATA_STALE": root / "orchestration" / "steps" / "preflight.py",
        "DIGEST_POST_CLOSE": root / "orchestration" / "steps" / "publish.py",
        "DIGEST_PRE_MARKET": root / "pre_market.py",
        "WEEKLY_REVIEW": root / "weekly_review.py",
    }
    for kind, path in expected.items():
        assert kind in path.read_text(encoding="utf-8"), f"{kind} missing from {path}"
