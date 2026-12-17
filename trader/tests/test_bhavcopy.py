"""
Unit tests for NSE Bhavcopy ingestion, strict CSV parsing, backward split/bonus
adjustment, ledger ex-date adjustments, universe coverage guards, BE restrictions,
and pandas median-volume ranking.
"""
from __future__ import annotations

import hashlib
from datetime import date
from unittest.mock import MagicMock, patch

import httpx
import pytest

from trader.discovery.scanner import scan_candidates, score_universe_bars
from trader.ingestion.bhavcopy import (
    adjust_bars_for_splits,
    apply_split_events_to_ledger,
    deduplicate_symbol_bars,
    parse_bhavcopy_csv,
    sync_bhavcopy_history,
)
from trader.ingestion.restrictions import check_restriction_status
from trader.ledger.paper_trade import PaperTradingLedger, Position
from trader.nse import BhavcopyBlockedError, NSEClient


def _sample_csv() -> bytes:
    lines = [
        "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER, ISIN_CODE",
        " RELIANCE , EQ , 16-Dec-2026 , 1270.00 , 1272.00 , 1290.00 , 1265.00 , 1285.00 , 1285.00 , 1278.00 , 5000000 , 63900.0 , 120000 , 2800000 , 56.00 , INE002A01018 ",
        " RELIANCE , BL , 16-Dec-2026 , 1270.00 , 1272.00 , 1272.00 , 1272.00 , 1272.00 , 1272.00 , 1272.00 , 9999999 , 99999.0 , 1 , - , - , INE002A01018 ",
        " STLTECH , BE , 16-Dec-2026 , 100.00 , 101.00 , 103.00 , 99.00 , 102.00 , 102.00 , 101.00 , 200000 , 202.0 , 4000 , - , - , INE089C01029 ",
    ]
    return "\n".join(lines).encode("utf-8")


class TestBhavcopyParsing:
    def test_parses_whitespace_eq_be_drops_bl_and_coerces_dashes(self):
        rows, univ_cnt = parse_bhavcopy_csv(
            _sample_csv(),
            date(2026, 12, 16),
            universe_symbols={"RELIANCE", "STLTECH"},
        )
        assert univ_cnt == 2
        assert len(rows) == 2
        by_key = {(r["symbol"], r["series"]): r for r in rows}
        assert ("RELIANCE", "BL") not in by_key
        rel = by_key[("RELIANCE", "EQ")]
        assert rel["volume"] == 5_000_000
        assert rel["deliv_qty"] == 2_800_000
        assert rel["deliv_pct"] == pytest.approx(56.0)

        stl = by_key[("STLTECH", "BE")]
        assert stl["deliv_qty"] is None
        assert stl["deliv_pct"] is None

    def test_schema_mismatch_raises_loudly(self):
        bad_csv = b"SYM,SER,CLOSE\nRELIANCE,EQ,1285\n"
        with pytest.raises(ValueError, match="schema mismatch"):
            parse_bhavcopy_csv(bad_csv, date(2026, 12, 16))


class TestSplitAdjustmentAndLedger:
    def test_5_for_1_split_adjusts_history_and_volumes_inversely(self):
        raw = [
            {"trade_date": "2026-12-14", "series": "EQ", "prev_close": 990.0, "open": 995.0, "high": 1010.0, "low": 990.0, "close": 1000.0, "volume": 100_000},
            {"trade_date": "2026-12-15", "series": "EQ", "prev_close": 1001.0, "open": 1000.0, "high": 1005.0, "low": 995.0, "close": 1000.0, "volume": 120_000},
            # Ex-date 5:1 split: exchange sets prev_close = 200 vs prior close 1000 -> factor = 0.2
            {"trade_date": "2026-12-16", "series": "EQ", "prev_close": 200.0, "open": 202.0, "high": 208.0, "low": 199.0, "close": 205.0, "volume": 650_000},
        ]
        adj, events = adjust_bars_for_splits(raw, symbol="INFY")
        assert len(events) == 1
        assert events[0].ex_date == "2026-12-16"
        assert events[0].factor == pytest.approx(0.2)

        assert adj[0]["close"] == pytest.approx(200.0)
        assert adj[0]["volume"] == 500_000
        assert adj[1]["close"] == pytest.approx(200.0)
        assert adj[1]["volume"] == 600_000
        assert adj[2]["close"] == pytest.approx(205.0)
        assert adj[2]["volume"] == 650_000

    def test_apply_split_events_adjusts_open_positions_and_queued_orders(self):
        ledger = PaperTradingLedger.from_scratch("2026-12-16")
        ledger.positions["INFY"] = Position(
            ticker="INFY", sector="IT", qty=10, avg_price=1000.0,
            entry_date="2026-12-10", days_held=4, stop_loss_price=950.0,
            target_price=1100.0, horizon_days=10, current_price=1000.0,
        )
        queued = [{
            "id": 7, "created_date": "2026-12-15", "symbol": "INFY",
            "qty": 5, "entry_low": 990.0, "entry_high": 1005.0,
            "stop": 940.0, "target1": 1120.0, "target2": 1200.0,
        }]
        raw = [
            {"trade_date": "2026-12-15", "series": "EQ", "prev_close": 1000.0, "open": 1000.0, "high": 1005.0, "low": 995.0, "close": 1000.0, "volume": 100_000},
            {"trade_date": "2026-12-16", "series": "EQ", "prev_close": 200.0, "open": 201.0, "high": 205.0, "low": 198.0, "close": 203.0, "volume": 500_000},
        ]
        _, events = adjust_bars_for_splits(raw, symbol="INFY")
        applied = apply_split_events_to_ledger(
            trade_date="2026-12-16",
            ledger=ledger,
            queued_orders=queued,
            split_events={"INFY": events},
        )
        assert len(applied) == 1
        assert ledger.positions["INFY"].qty == 50
        assert ledger.positions["INFY"].avg_price == pytest.approx(200.0)
        assert ledger.positions["INFY"].stop_loss_price == pytest.approx(190.0)
        assert ledger.positions["INFY"].target_price == pytest.approx(220.0)

        assert queued[0]["qty"] == 25
        assert queued[0]["entry_high"] == pytest.approx(201.0)
        assert queued[0]["stop"] == pytest.approx(188.0)

    def test_deduplicate_prefers_eq_over_be_on_same_day(self):
        rows = [
            {"trade_date": "2026-12-15", "series": "BE", "open": 10, "high": 11, "low": 9, "close": 10, "volume": 100},
            {"trade_date": "2026-12-15", "series": "EQ", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 500},
            {"trade_date": "2026-12-16", "series": "BE", "open": 11, "high": 12, "low": 10, "close": 11.5, "volume": 200},
        ]
        deduped = deduplicate_symbol_bars(rows)
        assert len(deduped) == 2
        assert deduped[0]["series"] == "EQ"
        assert deduped[1]["series"] == "BE"


class TestSyncCoverageAndFallback:
    def test_shrunk_universe_coverage_fails_closed(self):
        db = MagicMock()
        db.get_bhavcopy_distinct_dates.return_value = ["2026-12-15"]
        db.get_bhavcopy_ingest_info.return_value = None

        # Only 1 symbol in CSV vs ~497 required -> must fail closed!
        client = MagicMock()
        csv_bytes = _sample_csv()
        client.fetch_bhavcopy_csv.return_value = (csv_bytes, hashlib.sha256(csv_bytes).hexdigest())

        res = sync_bhavcopy_history(
            "2026-12-16",
            lookback_trading_days=2,
            backfill_sleep_seconds=0.0,
            db=db,
            nse_client=client,
            is_holiday_fn=lambda _d: False,
        )
        assert res.ready is False
        assert "Shrunk Bhavcopy universe coverage" in res.stale_reason
        db.upsert_bhavcopy_bars.assert_not_called()

    def test_blocked_403_triggers_yfinance_fallback_for_today_only(self):
        from trader.discovery.universe import get_equity_symbol_set
        eq_syms = sorted(get_equity_symbol_set())

        db = MagicMock()
        db.get_bhavcopy_distinct_dates.return_value = ["2026-12-15"]
        db.get_bhavcopy_ingest_info.return_value = None

        client = MagicMock()
        client.fetch_bhavcopy_csv.side_effect = BhavcopyBlockedError("403 blocked")

        fake_rows = [
            {"trade_date": "2026-12-16", "symbol": s, "series": "EQ", "open": 100.0, "high": 105.0, "low": 98.0, "close": 102.0, "volume": 10_000}
            for s in eq_syms
        ]
        res = sync_bhavcopy_history(
            "2026-12-16",
            lookback_trading_days=2,
            backfill_sleep_seconds=0.0,
            db=db,
            nse_client=client,
            is_holiday_fn=lambda _d: False,
            yf_fallback_fn=lambda _syms, _d: fake_rows,
        )
        assert res.ready is True
        assert res.used_yfinance_fallback is True
        assert res.blocked is True
        db.upsert_bhavcopy_bars.assert_called_once()

    def test_nse_client_fetch_bhavcopy_404_and_403(self):
        mock_http = MagicMock(spec=httpx.Client)
        mock_http.cookies = {"nsit": "ok"}

        resp_200 = MagicMock(spec=httpx.Response, status_code=200, content=b"col1,col2\na,b\n")
        resp_200.raise_for_status.return_value = None
        resp_404 = MagicMock(spec=httpx.Response, status_code=404)
        resp_403 = MagicMock(spec=httpx.Response, status_code=403)

        c = NSEClient(max_retries=2, backoff_base=0.0)
        mock_http.get.side_effect = [resp_200, resp_404]
        assert c.fetch_bhavcopy_csv(date(2026, 12, 16), client=mock_http) is None

        c2 = NSEClient(max_retries=2, backoff_base=0.0)
        mock_http.get.side_effect = [resp_200, resp_403, resp_200, resp_403]
        with patch("trader.nse.client.time.sleep"):
            with pytest.raises(BhavcopyBlockedError):
                c2.fetch_bhavcopy_csv(date(2026, 12, 16), client=mock_http)


class TestScannerMedianAndRestrictions:
    def test_median_volume_ignores_outlier_and_zero_volume_days(self):
        bars = []
        for i in range(20):
            # One outlier block deal (10M) and two zero-volume days; typical volume = 100k
            if i == 5:
                vol = 10_000_000
            elif i in (7, 8):
                vol = 0
            else:
                vol = 100_000
            bars.append({"open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0, "volume": vol, "deliv_pct": 52.0})
        # Day 21: 250k volume -> 2.5x median (even though mean would be ~600k due to the 10M outlier!)
        bars.append({"open": 101.0, "high": 106.0, "low": 100.5, "close": 105.0, "volume": 250_000, "deliv_pct": 62.0})

        df = score_universe_bars({"TCS": bars})
        assert len(df) == 1
        assert df.iloc[0]["symbol"] == "TCS"
        assert df.iloc[0]["vol_ratio"] == pytest.approx(2.5)
        assert "median" in df.iloc[0]["trigger"]
        assert "62% deliv" in df.iloc[0]["trigger"]

    def test_skips_short_history_renamed_symbols(self):
        short_bars = [{"open": 100, "high": 105, "low": 99, "close": 104, "volume": 500_000} for _ in range(10)]
        df = score_universe_bars({"RENAMED": short_bars})
        assert df.empty

    def test_be_series_marked_restricted_for_gate(self):
        assert check_restriction_status("STLTECH", "2026-12-16", series="BE") == "RESTRICTED"

    def test_scan_candidates_propagates_series_and_deliv_pct(self):
        bars = [
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 100_000, "deliv_pct": 40.0, "series": "BE"}
            for _ in range(20)
        ]
        bars.append({"open": 101.0, "high": 106.0, "low": 100.5, "close": 105.0, "volume": 300_000, "deliv_pct": 58.0, "series": "BE"})
        cands = scan_candidates(market_bars={"STLTECH": bars}, max_candidates=8)
        assert len(cands) == 1
        assert cands[0].series == "BE"
        assert cands[0].deliv_pct == pytest.approx(58.0)


def test_postgres_disables_prepared_statements_and_avoids_executemany():
    from trader.storage import postgres

    mock_cur = MagicMock()
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_cur.__enter__.return_value = mock_cur
    mock_conn.cursor.return_value = mock_cur

    with patch("psycopg.connect", return_value=mock_conn) as mock_connect:
        postgres._get_connection()
        assert mock_connect.call_args.kwargs.get("prepare_threshold") is None

    rows = [
        {"symbol": "TCS", "series": "EQ", "open": 100, "high": 105, "low": 99, "close": 102, "volume": 1000},
        {"symbol": "INFY", "series": "EQ", "open": 200, "high": 205, "low": 199, "close": 202, "volume": 2000},
    ]
    with patch("trader.storage.postgres._get_connection", return_value=mock_conn):
        written = postgres.upsert_bhavcopy_bars("2026-12-16", rows, file_sha256="abc", universe_count=2)

    assert written == 2
    mock_cur.executemany.assert_not_called()
    assert mock_cur.execute.call_count == 2
    assert all(call.kwargs.get("prepare") is False for call in mock_cur.execute.call_args_list)


def test_sync_fills_recent_tail_gap_even_when_old_rows_exceed_lookback():
    from trader.discovery.universe import get_equity_symbol_set
    eq_syms = sorted(get_equity_symbol_set())

    db = MagicMock()
    # DB already has 10 old rows (>= lookback_trading_days=5) ending 2026-12-10, leaving 2026-12-11..2026-12-14 missing
    db.get_bhavcopy_distinct_dates.return_value = [
        f"2026-12-{d:02d}" for d in range(1, 11)
    ]
    db.get_bhavcopy_ingest_info.return_value = None

    csv_lines = [
        "SYMBOL,SERIES,DATE1,PREV_CLOSE,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY,DELIV_PER"
    ] + [f"{s},EQ,14-Dec-2026,100,100,102,99,101,10000,5000,50.0" for s in eq_syms]
    csv_bytes = "\n".join(csv_lines).encode("utf-8")

    client = MagicMock()
    client.fetch_bhavcopy_csv.return_value = (csv_bytes, "sha")

    res = sync_bhavcopy_history(
        "2026-12-14",
        lookback_trading_days=5,
        backfill_sleep_seconds=0.0,
        db=db,
        nse_client=client,
        is_holiday_fn=lambda _d: False,
    )
    assert res.ready is True
    # 2026-12-11 (Fri) is between max(prior=2026-12-10) and 2026-12-14 (Mon), so it must be backfilled
    assert "2026-12-11" in res.backfilled_dates


def test_truncated_sec_bhavdata_full_falls_back_to_udiff_and_mto():
    import io
    import zipfile
    from trader.discovery.universe import get_equity_symbol_set
    from trader.ingestion.bhavcopy import parse_mto_delivery, parse_udiff_bhavcopy_zip

    eq_syms = sorted(get_equity_symbol_set())
    mto_bytes = (
        "Record Type,Sr No,Name of Security,Series,Qty,DelivQty,DelivPct\n"
        f"20,1,{eq_syms[0]},EQ,100000,62500,62.50\n"
    ).encode("utf-8")
    deliv = parse_mto_delivery(mto_bytes)
    assert deliv[(eq_syms[0], "EQ")] == (62500, 62.50)

    udiff_lines = [
        "TradDt,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol,TtlTrfVal"
    ] + [
        f"2026-12-17,INE000A01001,{s},EQ,100,104,99,103,103,100,100000,10300000.0"
        for s in eq_syms
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("BhavCopy_NSE_CM_0_0_0_20261217_F_0000.csv", "\n".join(udiff_lines))
    zip_bytes = buf.getvalue()

    parsed, cnt = parse_udiff_bhavcopy_zip(zip_bytes, date(2026, 12, 17), delivery_map=deliv)
    assert cnt == len(eq_syms)
    first = next(r for r in parsed if r["symbol"] == eq_syms[0])
    assert first["deliv_qty"] == 62500
    assert first["deliv_pct"] == pytest.approx(62.50)

    # Simulate today's failure: sec_bhavdata_full returns truncated 198/497 CSV, UDiFF + MTO succeeds with full 497/497
    db = MagicMock()
    db.get_bhavcopy_distinct_dates.return_value = ["2026-12-16"]
    db.get_bhavcopy_ingest_info.return_value = None

    client = MagicMock()
    truncated_bytes = _sample_csv()
    client.fetch_bhavcopy_csv.return_value = (truncated_bytes, "truncsha")
    client.fetch_udiff_bhavcopy_zip.return_value = (zip_bytes, "udiffsha")
    client.fetch_mto_delivery_dat.return_value = (mto_bytes, "mtosha")

    res = sync_bhavcopy_history(
        "2026-12-17",
        lookback_trading_days=2,
        backfill_sleep_seconds=0.0,
        db=db,
        nse_client=client,
        is_holiday_fn=lambda _d: False,
    )
    assert res.ready is True
    assert res.universe_coverage == len(eq_syms)
    assert res.file_sha256 == "udiffsha"
    assert db.upsert_bhavcopy_bars.call_args.kwargs.get("source") == "nse_udiff_bhavcopy"


def test_sync_retries_when_truncated_on_first_poll_attempt():
    from trader.discovery.universe import get_equity_symbol_set

    eq_syms = sorted(get_equity_symbol_set())
    full_lines = [
        "SYMBOL,SERIES,DATE1,PREV_CLOSE,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_QTY,DELIV_PER"
    ] + [f"{s},EQ,17-Dec-2026,100,100,102,99,101,10000,5000,50.0" for s in eq_syms]
    full_bytes = "\n".join(full_lines).encode("utf-8")

    db = MagicMock()
    db.get_bhavcopy_distinct_dates.return_value = ["2026-12-16"]
    db.get_bhavcopy_ingest_info.return_value = None

    client = MagicMock()
    # First attempt: truncated; Second attempt: complete
    client.fetch_bhavcopy_csv.side_effect = [
        (_sample_csv(), "trunc"),
        (full_bytes, "fullsha"),
    ]
    client.fetch_udiff_bhavcopy_zip.return_value = None

    with patch("trader.ingestion.bhavcopy.time.sleep"):
        res = sync_bhavcopy_history(
            "2026-12-17",
            lookback_trading_days=2,
            poll_attempts=2,
            poll_interval_seconds=1.0,
            backfill_sleep_seconds=0.0,
            db=db,
            nse_client=client,
            is_holiday_fn=lambda _d: False,
        )
    assert res.ready is True
    assert res.file_sha256 == "fullsha"
