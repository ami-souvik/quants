"""
Tests for the deterministic full-EQ screening pipeline, corporate-action adjustment,
universe filters, pure deterministic gates, gate regression baseline, point-in-time
safety, replay simulation, and legacy/shadow/deterministic modes.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from trader.autopilot.gate import (
    evaluate_autopilot_gate,
    evaluate_deterministic_gates,
)
from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.screen import ScreenConfig
from trader.config.settings import Settings
from trader.data.backfill_bhavcopy import plan_backfill_dates
from trader.data.eod_store import (
    apply_corporate_action_to_bars,
    candidate_trading_dates_for_gap_fill,
    detect_corporate_actions,
    parse_full_eq_bhavcopy_csv,
)
from trader.discovery.calendar import EventCheckResult
from trader.discovery.screen import (
    build_eligible_universe,
    classify_equity_exclusion,
    compute_screen_features,
    run_deterministic_screen,
    slice_bars_up_to,
)
from trader.levels.calculator import LevelsResult
from trader.orchestration.steps.research import run_research_step
from trader.ledger.paper_trade import PaperTradingLedger
from trader.research.replay_screen import run_replay, simulate_signal_forward

_BASELINE_PATH = Path(__file__).resolve().parent / "fixtures" / "gate_baseline.json"


def _trading_dates(n: int, start: str = "2025-01-01") -> list[str]:
    out: list[str] = []
    cur = date.fromisoformat(start)
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _make_symbol_bars(
    symbol: str,
    dates: list[str],
    closes: list[float],
    *,
    series: str = "EQ",
    volume: int = 1_000_000,
    spread: float = 1.0,
    delivery_pct: float = 50.0,
    isin: str = "INE002A01018",
    last_vol: int | None = None,
) -> list[dict]:
    rows: list[dict] = []
    for i, (d, c) in enumerate(zip(dates, closes)):
        vol = last_vol if (last_vol is not None and i == len(dates) - 1) else volume
        prev_c = closes[i - 1] if i > 0 else c
        rows.append({
            "symbol": symbol,
            "date": d,
            "series": series,
            "open": round(c - 0.2 * spread, 2),
            "high": round(c + spread, 2),
            "low": round(c - spread, 2),
            "close": round(c, 2),
            "prev_close": round(prev_c, 2),
            "volume": vol,
            "traded_value": round(c * vol, 2),
            "delivery_pct": delivery_pct,
            "isin": isin,
        })
    return rows


def _make_rules(**kwargs):
    prof = InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5)
    return get_effective_rules(prof, overrides=kwargs.get("overrides"))


# ── 1. Gate Regression Test (exact equality vs pre-refactor fixture) ─────────

class TestGateRegression:
    def test_evaluate_autopilot_gate_matches_baseline_exactly(self):
        expected = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
        rules = get_effective_rules(InvestorProfile(horizon="swing", risk_pct=0.01, max_positions=5))
        levels = LevelsResult(
            entry_low=990.0, entry_high=1000.0, stop_loss=950.0, stop_distance_pct=5.0,
            target1=1120.0, target2=1180.0, gross_rr=2.4, net_rr=2.25,
            qty=50, position_value_inr=50000.0, sizing_note="risk_rule",
            details={"target_method": "measured_move", "atr_14": 20.0, "nearest_support": 960.0},
        )
        base = dict(
            symbol="TCS", sector="IT", run_date="2026-06-02", rules=rules, levels=levels,
            scorecard_total=4.1, pm_samples=["BUY", "BUY", "BUY"],
            news_output={"sentiment_label": "BULLISH"},
            technical_output={"technical_signal": "BUY"},
            fundamentals_output={"fundamental_bias": "BULLISH"},
            bull_bear_output={"debate_winner": "BULL"},
            nav_inr=1_000_000.0, cash_inr=800_000.0, open_positions_count=1,
            circuit_breaker_buy_blocked=False, is_restricted=False, restriction_status="CLEAR",
            avg_traded_value_cr=25.0,
            event_check=EventCheckResult(calendar_readable=True, has_upcoming_event=False),
            data_is_fresh=True, is_circuit_locked=False, new_entries_today=0,
            sectors_entered_today=set(), recently_stopped_out=False,
            weekly_return_pct=0.5, daily_llm_cost_usd=0.10,
        )
        cases = {
            "all_pass": base,
            "g3_illiquid": {**base, "avg_traded_value_cr": 2.0},
            "g3_unknown": {**base, "restriction_status": "UNKNOWN"},
            "g6_g7_fail": {**base, "levels": LevelsResult(
                entry_low=990.0, entry_high=1000.0, stop_loss=900.0, stop_distance_pct=10.0,
                target1=1100.0, target2=1150.0, gross_rr=1.0, net_rr=0.92,
                qty=10, position_value_inr=10000.0, sizing_note="risk_rule",
                details={"target_method": "resistance"},
            )},
            "g10_unreadable": {**base, "event_check": EventCheckResult(
                calendar_readable=False, has_upcoming_event=False, event_detail="timeout"
            )},
            "g10_event": {**base, "event_check": EventCheckResult(
                calendar_readable=True, has_upcoming_event=True, event_detail="Results on 2026-06-03"
            )},
            "g11_stale": {**base, "data_is_fresh": False, "is_circuit_locked": True},
        }
        for name, kw in cases.items():
            actual = evaluate_autopilot_gate(**kw).as_dict()
            assert actual == expected[name], f"Mismatch for baseline case {name!r}"

    def test_evaluate_deterministic_gates_respects_unknown_policy(self):
        levels = LevelsResult(
            entry_low=99, entry_high=100, stop_loss=95, stop_distance_pct=5.0,
            target1=115, target2=122, gross_rr=3.0, net_rr=2.8,
            qty=10, position_value_inr=1000, sizing_note="risk_rule",
            details={"target_method": "measured_move"},
        )
        ev_unknown = EventCheckResult(calendar_readable=False, has_upcoming_event=False, event_detail="timeout")
        rules_block = get_effective_rules(settings=Settings(event_unknown_policy="block"))
        res_block = evaluate_deterministic_gates(
            symbol="ABC", run_date="2026-06-02", rules=rules_block,
            levels=levels, avg_traded_value_cr=10.0, event_check=ev_unknown,
        )
        assert not res_block.passed
        assert "G10" in res_block.failing_rules
        g10_ev = next(e for e in res_block.evaluations if e.gate_id == "G10")
        assert g10_ev.status == "UNKNOWN"

        rules_allow = get_effective_rules(settings=Settings(event_unknown_policy="allow"))
        res_allow = evaluate_deterministic_gates(
            symbol="ABC", run_date="2026-06-02", rules=rules_allow,
            levels=levels, avg_traded_value_cr=10.0, event_check=ev_unknown,
        )
        assert res_allow.passed

        res_replay = evaluate_deterministic_gates(
            symbol="ABC", run_date="2026-06-02", rules=rules_block,
            levels=levels, avg_traded_value_cr=10.0, event_check=ev_unknown,
            include_external=False,
        )
        assert res_replay.passed


# ── 2. Corporate Action Adjustment & Backfill Parsing ────────────────────────

class TestCorporateActionsAndStore:
    def test_synthetic_2_for_1_split_adjusts_prices_and_volume(self):
        bars = [
            {"symbol": "SPLITCO", "date": "2026-01-01", "series": "EQ", "open": 990.0, "high": 1020.0, "low": 980.0, "close": 1000.0, "prev_close": 995.0, "volume": 100_000, "traded_value": 1e8},
            {"symbol": "SPLITCO", "date": "2026-01-02", "series": "EQ", "open": 1000.0, "high": 1010.0, "low": 990.0, "close": 1000.0, "prev_close": 1000.0, "volume": 120_000, "traded_value": 1.2e8},
        ]
        # Ex-date 2026-01-03: NSE sets prev_close = 500.0 (2:1 split => factor = 0.5)
        incoming = [
            {"symbol": "SPLITCO", "date": "2026-01-03", "prev_close": 500.0, "open": 502.0, "high": 510.0, "low": 498.0, "close": 505.0, "volume": 250_000},
            {"symbol": "SMALLDIFF", "date": "2026-01-03", "prev_close": 101.5, "open": 101.5, "high": 102.0, "low": 101.0, "close": 101.8, "volume": 50_000},
        ]
        stored_prev = {"SPLITCO": 1000.0, "SMALLDIFF": 100.0}
        events = detect_corporate_actions(stored_prev, incoming, "2026-01-03", diff_threshold=0.02)
        assert len(events) == 1
        ev = events[0]
        assert ev.symbol == "SPLITCO"
        assert ev.date == "2026-01-03"
        assert ev.factor == pytest.approx(0.5, rel=1e-4)

        adj = apply_corporate_action_to_bars(bars, ev.symbol, ev.date, ev.factor)
        assert adj[0]["close"] == pytest.approx(500.0)
        assert adj[0]["volume"] == 200_000
        assert adj[1]["high"] == pytest.approx(505.0)
        assert adj[1]["volume"] == 240_000
        # Original input list not mutated
        assert bars[0]["close"] == 1000.0

    def test_parse_full_eq_bhavcopy_filters_only_eq(self):
        csv_text = (
            "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER, ISIN_CODE\n"
            "TCS, EQ, 02-Jun-2026, 3900, 3910, 3950, 3900, 3940, 3945, 3930, 100000, 3930.0, 5000, 55000, 55.0, INE467B01029\n"
            "SMALLBE, BE, 02-Jun-2026, 100, 101, 102, 99, 100, 100, 100, 5000, 5.0, 100, 5000, 100.0, INE000A01010\n"
            "SMESTOCK, SM, 02-Jun-2026, 80, 81, 82, 79, 80, 80, 80, 1000, 0.8, 10, -, -, INE111A01010\n"
        )
        rows = parse_full_eq_bhavcopy_csv(csv_text.encode("utf-8"), date(2026, 6, 2))
        assert [r["symbol"] for r in rows] == ["TCS"]
        assert rows[0]["traded_value"] == pytest.approx(3930.0 * 1e5)
        assert rows[0]["delivery_pct"] == pytest.approx(55.0)
        assert rows[0]["isin"] == "INE467B01029"

    def test_backfill_planner_is_resumable_and_chronological(self):
        existing = {"2026-06-01", "2026-06-02"}
        planned = plan_backfill_dates("2026-06-04", sessions=5, existing_dates=existing)
        iso = [d.isoformat() for d in planned]
        assert iso == sorted(iso)
        assert "2026-06-01" not in iso
        assert "2026-06-02" not in iso
        assert "2026-06-04" in iso

        gap = candidate_trading_dates_for_gap_fill(
            "2026-06-05", existing_dates={"2026-06-02"}, max_gap_sessions=5
        )
        gap_iso = [d.isoformat() for d in gap]
        assert gap_iso == ["2026-06-03", "2026-06-04", "2026-06-05"]


# ── 3. Universe Filters ──────────────────────────────────────────────────────

class TestEligibleUniverse:
    def test_series_etf_reit_history_price_liquidity_cooldown_filters(self):
        dates = _trading_dates(130, start="2025-01-01")
        trade_date = dates[-1]
        all_rows: list[dict] = []

        # Valid company equity
        all_rows += _make_symbol_bars("GOODCO", dates, [200.0] * 130, volume=500_000, isin="INE002A01018")
        # Non-EQ series (BE)
        all_rows += _make_symbol_bars("BECO", dates, [200.0] * 130, series="BE", volume=500_000, isin="INE002A01019")
        # ETF excluded by INF ISIN
        all_rows += _make_symbol_bars("NIFTYBEES", dates, [250.0] * 130, volume=500_000, isin="INF204KB14I2")
        # ETF excluded by heuristic (no ISIN)
        all_rows += _make_symbol_bars("GOLDETF", dates, [60.0] * 130, volume=500_000, isin="")
        # REIT excluded by symbol
        all_rows += _make_symbol_bars("EMBASSY", dates, [350.0] * 130, volume=500_000, isin="INE041025011")
        # Insufficient history (<120 bars)
        all_rows += _make_symbol_bars("NEWIPO", dates[-60:], [200.0] * 60, volume=500_000, isin="INE100A01010")
        # Below MIN_PRICE (50)
        all_rows += _make_symbol_bars("PENNY", dates, [25.0] * 130, volume=5_000_000, isin="INE101A01010")
        # Illiquid (< ₹5 Cr/day avg traded value)
        all_rows += _make_symbol_bars("ILLIQ", dates, [100.0] * 130, volume=100_000, isin="INE102A01010")
        # In 5-session corporate-action cooldown
        all_rows += _make_symbol_bars("SPLITCO", dates, [200.0] * 130, volume=500_000, isin="INE103A01010")

        df = pd.DataFrame(all_rows)
        rules = _make_rules()
        res = build_eligible_universe(
            df,
            trade_date,
            rules,
            ScreenConfig(),
            cooldown_symbols={"SPLITCO"},
        )
        assert res.healthy is True
        assert res.eligible_symbols == ["GOODCO"]
        assert res.excluded_counts["non_eq_series"] == 1
        assert res.excluded_counts["etf_mf"] == 2
        assert res.excluded_counts["reit_invit"] == 1
        assert res.excluded_counts["insufficient_history"] == 1
        assert res.excluded_counts["below_min_price"] == 1
        assert res.excluded_counts["illiquid"] == 1
        assert res.excluded_counts["ca_cooldown"] == 1

    def test_universe_health_guard_halts_below_70pct_median(self):
        dates = _trading_dates(125, start="2025-01-01")
        df = pd.DataFrame(_make_symbol_bars("ONLYONE", dates, [200.0] * 125, volume=500_000))
        res = build_eligible_universe(
            df,
            dates[-1],
            _make_rules(),
            ScreenConfig(),
            prior_eligible_counts=[100] * 20,
        )
        assert res.healthy is False
        assert "70%" in res.unhealthy_reason

    def test_classify_equity_exclusion_uses_master_ine_prefix(self):
        assert classify_equity_exclusion("RANDOM", isin="INE123A01010") is None
        assert classify_equity_exclusion("SOMEMF", isin="INF123A01010") == "etf_mf"
        assert classify_equity_exclusion("GOVTBOND", isin="IN0020200010") == "non_ine_isin"

    def test_nullable_parquet_string_na_isin_does_not_crash(self):
        dates = _trading_dates(125, start="2025-01-01")
        df = pd.DataFrame(_make_symbol_bars("CLEANCO", dates, [200.0] * 125, volume=500_000))
        df["isin"] = pd.Series([pd.NA] * len(df), dtype="string")
        res = build_eligible_universe(df, dates[-1], _make_rules(), ScreenConfig())
        assert "CLEANCO" in res.eligible_symbols


# ── 4. Features & Setups (Synthetic Bars) ────────────────────────────────────

class TestDeterministicSignals:
    def test_breakout_pullback_and_already_ran(self):
        dates = _trading_dates(130, start="2025-01-01")
        trade_date = dates[-1]

        # 1) Clean breakout: flat base around 100 -> final close 106 with 2x volume (not already_ran)
        bo_closes = [100.0 + (i * 0.05) for i in range(129)] + [112.0]
        # 2) Already ran: jumped >20% over 20 sessions
        ran_closes = [100.0] * 110 + [100.0 + (i * 1.5) for i in range(20)]
        # 3) Weak laggard for RS percentile denominator
        lag_closes = [120.0 - (i * 0.3) for i in range(130)]
        # 4) Pullback in uptrend: steady rise from 80 to 130, dips to touch SMA20 on T-1, recovers above SMA20 on T
        pb_closes = [80.0 + i * 0.45 for i in range(127)] + [134.0, 132.5, 136.0]
        # 5) Another steady uptrend symbol to ensure pullback ranks >= 60th RS pct
        mid_closes = [100.0 + i * 0.02 for i in range(130)]

        rows = (
            _make_symbol_bars("BRKCO", dates, bo_closes, volume=500_000, last_vol=1_200_000, spread=1.0)
            + _make_symbol_bars("RANCO", dates, ran_closes, volume=500_000, last_vol=1_500_000, spread=1.0)
            + _make_symbol_bars("LAGCO", dates, lag_closes, volume=500_000, spread=1.0)
            + _make_symbol_bars("PBCO", dates, pb_closes, volume=500_000, spread=2.5)
            + _make_symbol_bars("MIDCO", dates, mid_closes, volume=500_000, spread=1.0)
        )
        df = pd.DataFrame(rows)
        nifty_df = pd.DataFrame([{"date": d, "close": 22000.0 + i * 10.0} for i, d in enumerate(dates)])

        feat = compute_screen_features(
            df, ["BRKCO", "RANCO", "LAGCO", "PBCO", "MIDCO"], trade_date, nifty_df=nifty_df
        ).set_index("symbol")

        assert bool(feat.loc["BRKCO", "breakout_setup"]) is True
        assert bool(feat.loc["BRKCO", "already_ran"]) is False
        assert float(feat.loc["BRKCO", "vol_ratio"]) == pytest.approx(2.4, rel=1e-2)

        assert bool(feat.loc["RANCO", "already_ran"]) is True
        assert bool(feat.loc["RANCO", "breakout_setup"]) is False

        assert bool(feat.loc["PBCO", "trend"]) is True
        assert bool(feat.loc["PBCO", "touched_sma20_3d"]) is True
        assert float(feat.loc["PBCO", "rs_pct"]) >= 60.0
        assert bool(feat.loc["PBCO", "pullback_setup"]) is True

        assert bool(feat.loc["LAGCO", "qualifies"]) is False


# ── 5. Staged Gates, No Padding, Sector Cap, Point-in-Time ───────────────────

class TestStagedScreenAndPointInTime:
    def test_stops_at_8_never_pads_and_point_in_time_identical(self):
        dates = _trading_dates(140, start="2025-01-01")
        signal_date = dates[129]

        base_rows: list[dict] = []
        # Create 3 clean breakout symbols (so < 8 -> verifies NO padding!)
        for k in range(3):
            closes = [100.0 + i * 0.05 for i in range(129)] + [112.0 + k] + [112.0 + k] * 10
            sym_rows = _make_symbol_bars(
                f"BO{k}", dates, closes, volume=800_000, spread=1.0,
                isin=f"INE200A0101{k}",
            )
            # Spike volume on signal_date (index 129) and prior swing high at index 102
            sym_rows[129]["volume"] = 2_000_000
            sym_rows[129]["traded_value"] = round(sym_rows[129]["close"] * 2_000_000, 2)
            sym_rows[102]["high"] = 135.0
            base_rows += sym_rows

        # Add a symbol that will fail external event gate (only checked on survivors)
        ext_calls: list[str] = []
        def event_fn(sym: str) -> EventCheckResult:
            ext_calls.append(sym)
            return EventCheckResult(
                calendar_readable=True,
                has_upcoming_event=(sym == "BO1"),
                event_detail="Results soon" if sym == "BO1" else "",
            )

        df_clean = pd.DataFrame(base_rows)
        rules = _make_rules()

        res_clean = run_deterministic_screen(
            bars_df=df_clean,
            trade_date=signal_date,
            rules=rules,
            nav_inr=1_000_000.0,
            run_external_gates=True,
            event_check_fn=event_fn,
            restriction_status_fn=lambda _s: "CLEAR",
        )
        # Never pads to 8; BO1 blocked by event window so exactly 2 pass
        assert len(res_clean.selected) == 2
        assert "BO1" in ext_calls
        assert "BO1" not in [c.symbol for c in res_clean.selected]
        assert res_clean.funnel_counts["selected_count"] == 2

        # Point-in-time test: drastically mutate ALL bars strictly after signal_date
        df_mutated = df_clean.copy()
        future_mask = df_mutated["date"] > signal_date
        df_mutated.loc[future_mask, "close"] = 99999.0
        df_mutated.loc[future_mask, "high"] = 99999.0
        df_mutated.loc[future_mask, "volume"] = 999_999_999

        res_mutated = run_deterministic_screen(
            bars_df=df_mutated,
            trade_date=signal_date,
            rules=rules,
            nav_inr=1_000_000.0,
            run_external_gates=True,
            event_check_fn=lambda s: EventCheckResult(
                calendar_readable=True, has_upcoming_event=(s == "BO1"),
                event_detail="Results soon" if s == "BO1" else "",
            ),
            restriction_status_fn=lambda _s: "CLEAR",
        )
        assert [c.symbol for c in res_mutated.selected] == [c.symbol for c in res_clean.selected]
        assert res_mutated.screen_rows == res_clean.screen_rows
        assert res_mutated.funnel_counts == res_clean.funnel_counts

    def test_sector_cap_limits_to_3_per_sector(self):
        # Use 4 IT symbols from nse500.csv so meta.sector == "IT"
        it_syms = ["TCS", "INFY", "WIPRO", "HCLTECH"]
        dates = _trading_dates(130, start="2025-01-01")
        rows: list[dict] = []
        for idx, sym in enumerate(it_syms):
            closes = [500.0 + i * 0.2 for i in range(129)] + [550.0 + idx]
            rows += _make_symbol_bars(sym, dates, closes, volume=800_000, last_vol=2_000_000, spread=2.0)

        res = run_deterministic_screen(
            bars_df=pd.DataFrame(rows),
            trade_date=dates[-1],
            rules=_make_rules(),
            nav_inr=1_000_000.0,
            run_external_gates=False,
        )
        it_selected = [c for c in res.selected if c.sector == "IT"]
        assert len(it_selected) <= 3
        capped = [r for r in res.screen_rows if r["stage_reached"] == "sector_cap"]
        if len(res.screen_rows) == 4 and all(r["rank"] is not None for r in res.screen_rows):
            assert len(capped) == 1

    def test_external_gates_stop_after_8_pass(self):
        dates = _trading_dates(130, start="2025-01-01")
        rows: list[dict] = []
        # 12 distinct clean breakouts with a prior swing high ~30 bars ago giving resistance target >= 2.2 net R:R
        for k in range(12):
            closes = [100.0 + i * 0.05 for i in range(129)] + [112.0 + k * 0.1]
            sym_rows = _make_symbol_bars(
                f"PASS{k:02d}", dates, closes, volume=800_000, last_vol=2_000_000, spread=1.0,
                isin=f"INE300A010{k:02d}",
            )
            # Add a prior swing high at bar -28 (inside 40-bar lookback, outside 20-bar breakout lookback)
            sym_rows[-28]["high"] = 135.0
            rows += sym_rows
        # Assign distinct sectors so sector cap doesn't trigger (patch get_ticker_meta)
        import trader.discovery.screen as screen_mod
        from trader.discovery.universe import TickerMeta
        orig_meta = screen_mod.get_ticker_meta
        screen_mod.get_ticker_meta = lambda sym, isin="": TickerMeta(symbol=sym, name=sym, sector=f"SEC_{sym}")
        ext_calls: list[str] = []
        try:
            res = run_deterministic_screen(
                bars_df=pd.DataFrame(rows),
                trade_date=dates[-1],
                rules=_make_rules(),
                nav_inr=1_000_000.0,
                run_external_gates=True,
                event_check_fn=lambda s: (ext_calls.append(s) or EventCheckResult(calendar_readable=True, has_upcoming_event=False)),
                restriction_status_fn=lambda _s: "CLEAR",
            )
        finally:
            screen_mod.get_ticker_meta = orig_meta
        assert res.funnel_counts["passed_g7_count"] >= 9
        assert len(res.selected) == 8
        assert len(ext_calls) == 8
        assert all(r["levels"]["target_method"] == "resistance" for r in res.screen_rows if r["selected"])


# ── 6. Legacy Mode Default & Zero-Candidate Zero-Cost Behaviour ──────────────

class TestModesAndResearchStep:
    def test_default_screen_mode_is_legacy(self):
        assert Settings().screen_mode == "legacy"

    def test_override_empty_candidates_incurs_zero_llm_calls(self):
        graph = MagicMock()
        ledger = PaperTradingLedger.from_scratch("2026-06-02")
        res = run_research_step(
            trade_date="2026-06-02",
            rules=_make_rules(),
            ledger=ledger,
            compiled_graph=graph,
            daily_cost_ref=[0.0],
            macro_ctx={},
            fii_dii={},
            lessons_context="",
            max_candidates=8,
            fetch_bars_fn=lambda _s: [],
            build_market_data_fn=lambda _s: {},
            fetch_news_fn=lambda _s, _n: [],
            fetch_corp_actions_fn=lambda _s: [],
            restriction_status_fn=lambda _s: "CLEAR",
            override_candidates=[],
            override_scanned_count=1842,
        )
        assert res.candidates == []
        assert res.total_cost_usd == 0.0
        assert res.scanned_count == 1842
        graph.invoke.assert_not_called()


# ── 7. Replay Simulation & Point-in-Time Guard ───────────────────────────────

class TestReplay:
    def test_replay_gap_above_expires_and_stop_before_target(self):
        rules = _make_rules()
        cfg = ScreenConfig()
        levels = {"entry_high": 100.0, "stop_loss": 95.0, "target1": 112.0, "stop_pct": 5.0, "target_method": "measured_move", "net_rr": 2.2, "qty": 10}

        # Gap above 100 * 1.015 = 101.5 -> EXPIRED
        t_gap = simulate_signal_forward(
            signal_date="2026-01-01", symbol="GAPCO", setups=["breakout"], levels=levels,
            future_bars=[{"date": "2026-01-02", "open": 103.0, "high": 115.0, "low": 102.0, "close": 114.0, "volume": 1000}],
            rules=rules, config=cfg,
        )
        assert t_gap.status == "EXPIRED"
        assert "gap above" in t_gap.expiry_reason

        # Both stop (95) and target (112) hit in same bar -> STOP_HIT first!
        t_both = simulate_signal_forward(
            signal_date="2026-01-01", symbol="BOTHCO", setups=["breakout"], levels=levels,
            future_bars=[{"date": "2026-01-02", "open": 100.0, "high": 115.0, "low": 94.0, "close": 110.0, "volume": 1000}],
            rules=rules, config=cfg,
        )
        assert t_both.status == "FILLED"
        assert t_both.exit_reason == "STOP_HIT"
        assert t_both.net_r is not None and t_both.net_r < -1.0

    def test_replay_never_reads_bars_after_d(self, monkeypatch):
        dates = _trading_dates(128, start="2025-01-01")
        df = pd.DataFrame(_make_symbol_bars("PITCO", dates, [100.0 + i * 0.2 for i in range(128)], volume=1_000_000))
        seen_max_dates: list[tuple[str, str]] = []

        import trader.research.replay_screen as replay_mod
        real_screen = replay_mod.run_deterministic_screen

        def spy_screen(**kwargs):
            bdf = kwargs["bars_df"]
            td = kwargs["trade_date"]
            mx = str(bdf["date"].max())[:10] if not bdf.empty else ""
            seen_max_dates.append((td, mx))
            assert mx <= td, f"Lookahead leak! trade_date={td}, max_bar_date={mx}"
            return real_screen(**kwargs)

        monkeypatch.setattr(replay_mod, "run_deterministic_screen", spy_screen)
        trades, summary = run_replay(bars_df=df, from_date=dates[121], to_date=dates[125])
        assert len(seen_max_dates) == 5
        assert summary["external_gates_skipped"] is True
        assert isinstance(trades, list)
