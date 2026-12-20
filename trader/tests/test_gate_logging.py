"""
Tests for full per-gate structured evaluation logging, funnel summary,
run_context persistence, UNKNOWN Slack alerts, and behaviour preservation.
"""
from __future__ import annotations

import logging
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from trader.alerts.slack import build_message, send
from trader.autopilot.gate import (
    compute_gate_funnel_counts,
    evaluate_autopilot_gate,
    format_candidate_gate_log,
    format_funnel_summary,
)
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import get_settings
from trader.discovery.calendar import EventCheckResult
from trader.discovery.scanner import Candidate
from trader.ledger.paper_trade import PaperTradingLedger
from trader.levels.calculator import compute_levels_and_size
from trader.orchestration.runner import _safe_agent_models_snapshot, run_daily
from trader.orchestration.steps.decide import run_decide_step
from trader.storage import postgres


def _make_bars(
    base: float = 1000.0,
    days: int = 25,
    spike_last: bool = False,
    flat_cap: float | None = None,
) -> list[dict]:
    bars: list[dict] = []
    for i in range(days):
        o = base + (i * 1.5 if flat_cap is None else 0.0)
        h = flat_cap if flat_cap is not None else o + 10.0
        l = o - 8.0
        c = o + 3.0 if not (spike_last and i == days - 1) else o + 25.0
        if spike_last and i == days - 1:
            h = c + 5.0
        bars.append({
            "date": f"2026-05-{i+1:02d}",
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "volume": 200_000 if not (spike_last and i == days - 1) else 500_000,
        })
    return bars


def _base_gate_kwargs(**overrides) -> dict:
    rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
    bars = _make_bars(1000.0, days=25, spike_last=True)
    levels = compute_levels_and_size(bars, nav_inr=1_000_000.0, rules=rules)
    kw = dict(
        symbol="TCS",
        sector="IT",
        run_date="2026-06-02",
        rules=rules,
        levels=levels,
        scorecard_total=4.15,
        pm_samples=["BUY", "BUY", "BUY"],
        news_output={"sentiment_label": "BULLISH"},
        technical_output={"technical_signal": "BUY"},
        fundamentals_output={"fundamental_bias": "BULLISH"},
        bull_bear_output={"debate_winner": "BULL"},
        nav_inr=1_000_000.0,
        cash_inr=900_000.0,
        open_positions_count=1,
        circuit_breaker_buy_blocked=False,
        is_restricted=False,
        restriction_status="CLEAR",
        avg_traded_value_cr=25.0,
        event_check=EventCheckResult(calendar_readable=True, has_upcoming_event=False, source="calendar_source"),
        data_is_fresh=True,
        is_circuit_locked=False,
        new_entries_today=0,
        sectors_entered_today=set(),
        recently_stopped_out=False,
        weekly_return_pct=0.4,
        daily_llm_cost_usd=0.12,
    )
    kw.update(overrides)
    return kw


class TestDecisionsUnchanged:
    def test_gate_decisions_identical_with_and_without_diagnostics(self):
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
        bars = _make_bars(1000.0, days=25)
        levels = compute_levels_and_size(bars, nav_inr=1_000_000.0, rules=rules)

        scenarios = [
            _base_gate_kwargs(),
            _base_gate_kwargs(levels=levels, pm_samples=["BUY", "HOLD", "BUY"]),
            _base_gate_kwargs(restriction_status="UNKNOWN"),
            _base_gate_kwargs(avg_traded_value_cr=2.0),
            _base_gate_kwargs(scorecard_total=2.9),
            _base_gate_kwargs(event_check=EventCheckResult(calendar_readable=False, has_upcoming_event=False)),
            _base_gate_kwargs(weekly_return_pct=-4.5),
            _base_gate_kwargs(daily_llm_cost_usd=2.5),
            _base_gate_kwargs(open_positions_count=5),
        ]

        scorecard_extra = {
            "weighted_total": 4.15,
            "label": "Strong interest",
            "business_quality": {"score": 5, "reason": "Strong"},
            "growth": {"score": 4, "reason": "Steady"},
            "balance_sheet": {"score": 5, "reason": "Clean"},
            "valuation": {"score": 3, "reason": "Fair"},
            "technical_setup": {"score": 4, "reason": "Setup"},
            "catalyst_context": {"score": 4, "reason": "Catalyst"},
        }
        pm_details = [
            {"decision": "BUY", "confidence": 0.85},
            {"decision": "BUY", "confidence": 0.80},
            {"decision": "BUY", "confidence": 0.75},
        ]

        for base_kw in scenarios:
            plain = evaluate_autopilot_gate(**base_kw)
            enriched = evaluate_autopilot_gate(
                **base_kw,
                scorecard_output=scorecard_extra,
                pm_sample_details=pm_details,
                restriction_meta={"source": "nse_surveillance_api", "error": None, "series": "EQ"},
                circuit_breaker_meta={"drawdown_triggered": False},
                latest_bar_date="2026-06-02",
            )
            assert enriched.outcome == plain.outcome
            assert enriched.failing_rules == plain.failing_rules
            assert [r.as_dict() for r in enriched.rules] == [r.as_dict() for r in plain.rules]
            assert len(enriched.evaluations) == 14
            assert [ev.gate_id for ev in enriched.evaluations] == [f"G{i}" for i in range(1, 15)]

    def test_no_short_circuit_even_when_g1_fails(self):
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
        rules_off = rules.model_copy(update={"autopilot_enabled": False})
        res = evaluate_autopilot_gate(**_base_gate_kwargs(rules=rules_off, scorecard_total=2.1))
        assert res.outcome == "SKIPPED"
        assert "G1" in res.failing_rules
        assert "G8" in res.failing_rules
        assert len(res.evaluations) == 14
        ev_map = {e.gate_id: e for e in res.evaluations}
        assert ev_map["G1"].status == "FAIL"
        assert ev_map["G8"].status == "FAIL"
        assert ev_map["G9"].status == "PASS"


class TestStructuredGateDetails:
    def test_g6_details_capture_method_resistances_and_cost_components(self):
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
        bars = _make_bars(1000.0, days=25, spike_last=True)
        levels = compute_levels_and_size(bars, nav_inr=1_000_000.0, rules=rules)
        assert levels.details["target_method"] in ("resistance", "measured_move")

        res = evaluate_autopilot_gate(**_base_gate_kwargs(levels=levels))
        g6 = next(e for e in res.evaluations if e.gate_id == "G6")
        obs = g6.observed
        for key in (
            "entry_low", "entry_high", "stop_loss", "stop_distance", "stop_pct",
            "target1", "target_method", "resistances_considered", "gross_rr",
            "cost_per_share", "cost_components", "net_reward", "net_risk", "net_rr",
        ):
            assert key in obs, f"Missing G6 field {key}"
        assert "entry_round_trip_cost" in obs["cost_components"]
        assert "exit_slippage_cost" in obs["cost_components"]
        assert g6.threshold["min_rr"] == rules.min_rr

    def test_g8_g9_g3_g10_structured_records_and_unknowns(self):
        scorecard = {
            "weighted_total": 4.15,
            "label": "Strong interest",
            "business_quality": {"score": 5.0, "reason": "r"},
            "growth": {"score": 4.0, "reason": "r"},
            "balance_sheet": {"score": 5.0, "reason": "r"},
            "valuation": {"score": 3.0, "reason": "r"},
            "technical_setup": {"score": 4.0, "reason": "r"},
            "catalyst_context": {"score": 4.0, "reason": "r"},
        }
        pm_details = [
            {"decision": "BUY", "confidence": 0.90},
            {"decision": "BUY", "confidence": 0.80},
            {"decision": "HOLD", "confidence": 0.40},
        ]
        ev_chk = EventCheckResult(
            calendar_readable=False,
            has_upcoming_event=False,
            event_detail="Timeout",
            events_found=[],
            source="yfinance",
            error="HTTP 504",
        )
        res = evaluate_autopilot_gate(
            **_base_gate_kwargs(
                pm_samples=["BUY", "BUY", "HOLD"],
                restriction_status="UNKNOWN",
                event_check=ev_chk,
            ),
            scorecard_output=scorecard,
            pm_sample_details=pm_details,
            restriction_meta={"source": "nse_surveillance_api", "error": "ASM 403", "series": "EQ"},
        )
        ev_map = {e.gate_id: e for e in res.evaluations}

        assert ev_map["G3"].status == "UNKNOWN"
        assert ev_map["G3"].observed["error"] == "ASM 403"
        assert ev_map["G3"].observed["source"] == "nse_surveillance_api"

        assert ev_map["G8"].status == "PASS"
        assert ev_map["G8"].observed["criteria_scores"]["business_quality"] == 5.0
        assert ev_map["G8"].threshold["min_score"] == 3.5

        assert ev_map["G9"].status == "FAIL"
        assert ev_map["G9"].observed["agreement_pct"] == 66.67
        assert ev_map["G9"].observed["avg_confidence"] == 0.7
        assert len(ev_map["G9"].observed["samples"]) == 3

        assert ev_map["G10"].status == "UNKNOWN"
        assert ev_map["G10"].observed["error"] == "HTTP 504"
        assert ev_map["G10"].inputs["policy_applied"] == "block"

        line = format_candidate_gate_log(res)
        assert "[gate][TCS]" in line
        assert "G3=UNKNOWN" in line
        assert "G9=FAIL(2/3)" in line
        assert "G10=UNKNOWN" in line


class TestDecideFunnelAlertsAndPersistence:
    def test_decide_step_logs_funnel_persists_evals_and_alerts_on_unknown(self, caplog):
        caplog.set_level(logging.INFO)
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        bars = _make_bars(1000.0, days=25, spike_last=True)

        cands = [
            Candidate(symbol="TCS", name="TCS", sector="IT", trigger="breakout", watch_out="none", avg_traded_value_cr=50.0),
            Candidate(symbol="INFY", name="Infosys", sector="IT", trigger="breakout", watch_out="none", avg_traded_value_cr=40.0),
        ]
        states = {
            sym: {
                "market_data": {"bars": bars, "avg_traded_value_cr": 45.0, "latest_bar_date": "2026-06-02"},
                "pm_output": {"decision": "BUY", "horizon_days": 10, "primary_thesis": "t"},
                "pm_samples": ["BUY", "BUY", "BUY"],
                "pm_sample_details": [{"decision": "BUY", "confidence": 0.85}] * 3,
                "scorecard_output": {"weighted_total": 4.2, "label": "Strong interest"},
                "news_output": {"sentiment_label": "BULLISH"},
                "technical_output": {"technical_signal": "BUY"},
                "fundamentals_output": {"fundamental_bias": "BULLISH"},
                "bull_bear_output": {"debate_winner": "BULL"},
            }
            for sym in ("TCS", "INFY")
        }

        fake_db = MagicMock()
        # 1 out of 2 (50% > 30%) has UNKNOWN calendar
        def ev_fn(sym: str) -> EventCheckResult:
            if sym == "INFY":
                return EventCheckResult(calendar_readable=False, has_upcoming_event=False, source="yfinance", error="timeout")
            return EventCheckResult(calendar_readable=True, has_upcoming_event=False, source="yfinance")

        res = run_decide_step(
            trade_date="2026-06-02",
            rules=rules,
            ledger=ledger,
            candidates=cands,
            ticker_states=states,
            daily_llm_cost_usd=0.05,
            weekly_return_pct=0.2,
            stopped_out_dates={},
            db=fake_db,
            event_check_fn=ev_fn,
            restriction_status_fn=lambda _s: "CLEAR",
            restriction_meta_fn=lambda _s: {"source": "nse_surveillance_api", "error": None, "series": "EQ"},
            scanned_count=500,
        )

        # 2 candidates * 14 gates = 28 gate_evaluation rows
        assert len(res.gate_evaluations) == 28
        fake_db.put_gate_evaluations.assert_called_once()
        # Original watchlist skip_reasons & gate_results stay intact
        assert any(w["symbol"] == "INFY" and "G10" in w["skip_reasons"] for w in res.watchlist_records)
        assert res.funnel["scanned"] == 500
        assert res.funnel["candidates"] == 2
        assert res.funnel["researched"] == 2
        assert res.funnel["buy_proposals"] == 2
        assert res.funnel["candidates_with_unknown"] == 1
        assert res.funnel["unknown_gates"] == ["G10"]
        assert "[gate][funnel]" in caplog.text

        # Alert emitted & formatted
        assert res.unknown_alert_event is not None
        assert res.unknown_alert_event.kind == "GATE_DATA_UNKNOWN"
        msg = build_message(res.unknown_alert_event)
        assert "G10" in msg["text"]
        assert "50%" in msg["text"]

        # Alert dedupe works
        seen_keys: set[str] = set()
        def fake_insert_alert(**kwargs):
            k = kwargs["dedupe_key"]
            if k in seen_keys:
                return False
            seen_keys.add(k)
            return True

        with patch("trader.alerts.slack.postgres.insert_alert", side_effect=fake_insert_alert), \
             patch("trader.alerts.slack.postgres.update_alert_delivery"):
            get_settings.cache_clear()
            posted: list[dict] = []
            with patch.dict("os.environ", {"SLACK_ALERTS_ENABLED": "true", "SLACK_WEBHOOK_URL": "https://hooks.example.com/test"}):
                get_settings.cache_clear()
                ok1 = send(res.unknown_alert_event, post_fn=lambda _u, p: posted.append(p), is_holiday_fn=lambda _d: False)
                ok2 = send(res.unknown_alert_event, post_fn=lambda _u, p: posted.append(p), is_holiday_fn=lambda _d: False)
            get_settings.cache_clear()
        assert ok1 is True
        assert ok2 is False
        assert len(posted) == 1

    def test_db_logging_failure_never_breaks_decide_step(self, caplog):
        caplog.set_level(logging.WARNING)
        rules = get_effective_rules(InvestorProfile())
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        # Prior swing resistance around 1150 (~3x risk above entry ~1000) so target_method='resistance' clears net_rr >= 2.0
        bars = [
            {
                "date": f"2026-05-{i+1:02d}",
                "open": 1000.0,
                "high": 1150.0 if i == 5 else (1010.0 if i < 20 else 1015.0),
                "low": 965.0 if i == 15 else 990.0,
                "close": 1140.0 if i == 5 else 1000.0,
                "volume": 300_000,
            }
            for i in range(25)
        ]
        cands = [Candidate(symbol="TCS", name="TCS", sector="IT", trigger="breakout", watch_out="none", avg_traded_value_cr=50.0)]
        states = {
            "TCS": {
                "market_data": {"bars": bars, "latest_bar_date": "2026-06-02", "avg_traded_value_cr": 50.0},
                "pm_output": {"decision": "BUY"},
                "pm_samples": ["BUY", "BUY", "BUY"],
                "scorecard_output": {"weighted_total": 4.2},
                "news_output": {"sentiment_label": "BULLISH"},
                "technical_output": {"technical_signal": "BUY"},
                "fundamentals_output": {"fundamental_bias": "BULLISH"},
                "bull_bear_output": {"debate_winner": "BULL"},
            }
        }
        fake_db = MagicMock()
        fake_db.put_gate_evaluations.side_effect = RuntimeError("db down")

        res = run_decide_step(
            trade_date="2026-06-02",
            rules=rules,
            ledger=ledger,
            candidates=cands,
            ticker_states=states,
            daily_llm_cost_usd=0.01,
            weekly_return_pct=0.0,
            stopped_out_dates={},
            db=fake_db,
            event_check_fn=lambda _s: EventCheckResult(calendar_readable=True, has_upcoming_event=False),
            restriction_status_fn=lambda _s: "CLEAR",
        )
        assert len(res.selected_orders) == 1
        assert "Failed to persist gate_evaluations (non-fatal)" in caplog.text

    def test_put_gate_evaluations_and_run_context_upsert_and_dry_run(self):
        fake_cur = MagicMock()
        fake_conn = MagicMock()
        fake_conn.__enter__.return_value = fake_conn
        fake_conn.cursor.return_value.__enter__.return_value = fake_cur

        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=True, instance_id="main")):
            assert postgres.put_gate_evaluations([{"date": "2026-06-02", "symbol": "TCS", "gate_id": "G1"}]) == 0
            postgres.put_run_context({"date": "2026-06-02"})
            assert fake_cur.executemany.call_count == 0

        with patch("trader.storage.postgres.get_settings", return_value=MagicMock(dry_run=False, instance_id="main")), \
             patch("trader.storage.postgres._get_connection", return_value=fake_conn):
            rows = [
                {"date": "2026-06-02", "symbol": "TCS", "gate_id": f"G{i}", "status": "PASS"}
                for i in range(1, 15)
            ]
            written = postgres.put_gate_evaluations(rows)
            assert written == 14
            sql_eval = fake_cur.executemany.call_args[0][0]
            assert "ON CONFLICT (instance_id, date, symbol, gate_id) DO UPDATE" in sql_eval

            postgres.put_run_context({
                "date": "2026-06-02",
                "git_sha": "abc123",
                "agent_models": {"news_sentiment": "google/gemini-2.5-flash"},
                "effective_rules": {"min_rr": 2.0},
                "funnel": {"queued": 1},
            })
            sql_ctx = fake_cur.execute.call_args[0][0]
            assert "ON CONFLICT (instance_id, date) DO UPDATE" in sql_ctx

    def test_no_secrets_in_run_context_snapshot(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-ant")
        monkeypatch.setenv("GEMINI_API_KEY", "gem-secret-key")
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/secret")
        get_settings.cache_clear()
        settings = get_settings()
        snap = _safe_agent_models_snapshot(settings)
        rules_snap = get_effective_rules(settings=settings).model_dump()
        serialized = str({"agent_models": snap, "effective_rules": rules_snap})
        get_settings.cache_clear()
        assert "sk-secret-ant" not in serialized
        assert "gem-secret-key" not in serialized
        assert "hooks.slack.com/secret" not in serialized

    def test_migration_006_contains_tables_indexes_and_views(self):
        mig = (
            Path(__file__).resolve().parent.parent.parent
            / "supabase" / "migrations" / "006_gate_evaluations_and_run_context.sql"
        ).read_text(encoding="utf-8")
        for token in (
            "CREATE TABLE IF NOT EXISTS gate_evaluations",
            "UNIQUE (instance_id, date, symbol, gate_id)",
            "idx_gate_evaluations_instance_date",
            "CREATE TABLE IF NOT EXISTS run_context",
            "UNIQUE (instance_id, date)",
            "CREATE OR REPLACE VIEW v_gate_failures_7d",
            "CREATE OR REPLACE VIEW v_g6_detail",
            "target_method",
            "gross_rr",
            "net_rr",
            "stop_pct",
        ):
            assert token in mig

    def test_funnel_summary_format_and_e2e_past_date_run(self, monkeypatch):
        monkeypatch.setenv("IS_MOCK", "true")
        monkeypatch.setenv("DRY_RUN", "false")
        get_settings.cache_clear()

        saved_evals: list[dict] = []
        saved_ctx: list[dict] = []

        patches = [
            patch("trader.orchestration.runner.postgres.daily_run_already_completed", return_value=False),
            patch("trader.orchestration.runner.postgres.get_profile", return_value=None),
            patch("trader.orchestration.runner.postgres.get_rule_overrides", return_value={}),
            patch("trader.orchestration.runner.postgres.get_lessons", return_value=[]),
            patch("trader.orchestration.runner.postgres.get_nav_history", return_value=[]),
            patch("trader.orchestration.runner.postgres.get_latest_nav_before", return_value=None),
            patch("trader.orchestration.runner.postgres.get_open_positions", return_value=[]),
            patch("trader.orchestration.runner.postgres.get_pending_orders", return_value=[]),
            patch("trader.orchestration.runner.postgres.put_position"),
            patch("trader.orchestration.runner.postgres.put_pending_order"),
            patch("trader.orchestration.runner.postgres.put_gate_result"),
            patch("trader.orchestration.runner.postgres.put_gate_evaluations", side_effect=lambda rows: saved_evals.extend(rows) or len(rows)),
            patch("trader.orchestration.runner.postgres.put_run_context", side_effect=lambda ctx: saved_ctx.append(ctx)),
            patch("trader.orchestration.runner.postgres.put_watchlist_entry"),
            patch("trader.orchestration.runner.postgres.put_research_report"),
            patch("trader.orchestration.runner.postgres.put_nav"),
            patch("trader.orchestration.runner._persist_precomputed_metrics"),
            patch("trader.orchestration.steps.publish.send_batch", return_value=0),
            patch("trader.orchestration.steps.publish.send", return_value=True),
            patch("trader.orchestration.runner.send", return_value=True),
            patch("trader.storage.report.build_report", return_value={}),
            patch("trader.storage.report.persist_report"),
        ]
        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            run_daily("2026-12-15")

        get_settings.cache_clear()
        assert len(saved_ctx) == 1
        ctx = saved_ctx[0]
        assert ctx["date"] == "2026-12-15"
        assert "funnel" in ctx and "per_gate" in ctx["funnel"]
        gated = ctx["funnel"]["gated_candidates"]
        assert len(saved_evals) == gated * 14
        g6_rows = [r for r in saved_evals if r["gate_id"] == "G6"]
        assert len(g6_rows) == gated
        if g6_rows:
            assert "target_method" in g6_rows[0]["observed"]
            assert "net_rr" in g6_rows[0]["observed"]
