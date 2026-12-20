"""
Tests for the rolling full-EQ Parquet archive (`trader/data/parquet_archive.py`),
GitHub Release upload/download contract, and zero-Postgres-bars screen execution.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from trader.config.rules import InvestorProfile, get_effective_rules
from trader.config.settings import Settings
from trader.data.parquet_archive import (
    ARCHIVE_COLUMNS,
    GitHubReleaseArchive,
    filter_archive_range,
    get_archive_distinct_dates,
    ingest_rows_into_archive_df,
    load_archive_df,
    normalize_archive_df,
    prune_archive_df,
    save_archive_df,
    sync_eod_archive_daily,
)
from trader.ledger.paper_trade import PaperTradingLedger


def _row(sym: str, dt: str, close: float, prev_close: float | None = None, volume: int = 100_000) -> dict:
    return {
        "symbol": sym,
        "date": dt,
        "series": "EQ",
        "open": close - 1.0,
        "high": close + 2.0,
        "low": close - 2.0,
        "close": close,
        "prev_close": prev_close if prev_close is not None else close,
        "volume": volume,
        "traded_value": round(close * volume, 2),
        "delivery_pct": 48.5,
        "isin": "INE002A01018",
    }


def test_round_trip_dedup_and_prune(tmp_path: Path):
    archive_path = tmp_path / "eod_bars.parquet"
    rows = [
        _row("tcs", "2026-12-01", 3800.0),
        _row("TCS", "2026-12-01", 3810.0),  # duplicate -> keep last
        _row("TCS", "2026-12-02", 3850.0),
        _row("TCS", "2026-12-03", 3900.0),
        _row("INFY", "2026-12-02", 1500.0),
    ]
    df = normalize_archive_df(pd.DataFrame(rows))
    assert tuple(df.columns) == ARCHIVE_COLUMNS
    assert len(df) == 4
    assert float(df[(df["symbol"] == "TCS") & (df["date"] == "2026-12-01")]["close"].iloc[0]) == 3810.0

    save_archive_df(df, archive_path, max_sessions=2)
    assert archive_path.exists()
    reloaded = load_archive_df(archive_path)
    assert get_archive_distinct_dates(reloaded) == ["2026-12-02", "2026-12-03"]
    assert len(reloaded) == 3

    sliced = filter_archive_range(reloaded, "2026-12-03", "2026-12-03")
    assert len(sliced) == 1
    assert sliced.iloc[0]["symbol"] == "TCS"


def test_corporate_action_back_adjust_in_pandas():
    # 2:1 split on 2026-12-02: stored close 1000 vs bhavcopy prev_close 500 -> factor=0.5
    df = normalize_archive_df(pd.DataFrame([
        _row("RELIANCE", "2026-12-01", 1000.0, volume=100_000),
    ]))
    updated, events = ingest_rows_into_archive_df(
        df,
        "2026-12-02",
        [_row("RELIANCE", "2026-12-02", 510.0, prev_close=500.0, volume=250_000)],
    )
    assert len(events) == 1
    assert events[0].factor == 0.5

    prev_bar = updated[updated["date"] == "2026-12-01"].iloc[0]
    curr_bar = updated[updated["date"] == "2026-12-02"].iloc[0]
    assert prev_bar["close"] == 500.0
    assert prev_bar["volume"] == 200_000
    assert curr_bar["close"] == 510.0
    assert curr_bar["volume"] == 250_000


def test_sync_eod_archive_daily_downloads_updates_and_uploads(tmp_path: Path):
    archive_path = tmp_path / "eod_bars.parquet"
    seed_df = normalize_archive_df(pd.DataFrame([_row("TCS", "2026-12-14", 3800.0)]))
    save_archive_df(seed_df, archive_path)

    fake_release = MagicMock()
    fake_release.repo = "ami-souvik/quants"
    fake_release.is_configured = True
    fake_release.download_to.return_value = True
    fake_release.upload_from.return_value = "https://github.com/ami-souvik/quants/releases/download/eod-archive/eod_bars.parquet"

    fake_db = MagicMock()
    fake_nse = MagicMock()
    fake_nse._new_client.return_value = MagicMock()

    with patch(
        "trader.data.parquet_archive.fetch_full_eq_day",
        side_effect=lambda dt, **_kw: [_row("TCS", dt.isoformat(), 1920.0, prev_close=1900.0, volume=200_000)]
        if dt.isoformat() == "2026-12-15"
        else [],
    ):
        df, res = sync_eod_archive_daily(
            "2026-12-15",
            local_path=archive_path,
            max_sessions=520,
            release_client=fake_release,
            db=fake_db,
            nse_client=fake_nse,
            is_holiday_fn=lambda d: d not in ("2026-12-14", "2026-12-15"),
            sleep_seconds=0.0,
            persist=True,
        )

    assert res.target_ready is True
    assert res.ingested_dates == ["2026-12-15"]
    assert len(res.corporate_actions) == 1
    fake_release.download_to.assert_called_once_with(archive_path)
    fake_release.upload_from.assert_called_once_with(archive_path)
    fake_db.insert_corporate_action_events.assert_called_once()
    # Never touches raw eod_bars table in Postgres
    fake_db.upsert_eod_bars.assert_not_called()
    fake_db.get_eod_bars_range.assert_not_called()
    assert len(df) == 2


def test_sync_eod_archive_dry_run_skips_write_and_upload(tmp_path: Path):
    archive_path = tmp_path / "eod_bars.parquet"
    fake_release = MagicMock()
    fake_release.repo = "ami-souvik/quants"
    fake_release.is_configured = True
    fake_release.download_to.return_value = False

    fake_nse = MagicMock()
    fake_nse._new_client.return_value = MagicMock()

    with patch(
        "trader.data.parquet_archive.fetch_full_eq_day",
        side_effect=lambda dt, **_kw: [_row("TCS", dt.isoformat(), 3900.0)]
        if dt.isoformat() == "2026-12-15"
        else [],
    ):
        df, res = sync_eod_archive_daily(
            "2026-12-15",
            local_path=archive_path,
            release_client=fake_release,
            nse_client=fake_nse,
            sleep_seconds=0.0,
            persist=False,
        )

    assert res.target_ready is True
    assert len(df) == 1
    assert not archive_path.exists()
    fake_release.upload_from.assert_not_called()


def test_github_release_archive_upload_replaces_existing_asset(tmp_path: Path):
    archive_path = tmp_path / "eod_bars.parquet"
    save_archive_df(normalize_archive_df(pd.DataFrame([_row("TCS", "2026-12-15", 3900.0)])), archive_path)

    rel = GitHubReleaseArchive(
        repo="ami-souvik/quants",
        tag="eod-archive",
        asset_name="eod_bars.parquet",
        token="ghp_test_token_secret",
    )

    calls: list[tuple[str, str]] = []

    def fake_request(method: str, url: str, **_kwargs):
        calls.append((method, url))
        resp = MagicMock()
        if method == "GET":
            resp.status_code = 200
            resp.json.return_value = {
                "upload_url": "https://uploads.github.com/repos/ami-souvik/quants/releases/1/assets{?name,label}",
                "assets": [{"id": 99, "name": "eod_bars.parquet"}],
            }
        elif method == "DELETE":
            resp.status_code = 204
        elif method == "POST":
            resp.status_code = 201
            resp.json.return_value = {
                "browser_download_url": "https://github.com/ami-souvik/quants/releases/download/eod-archive/eod_bars.parquet"
            }
        resp.raise_for_status = MagicMock()
        return resp

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.request.side_effect = fake_request

    with patch("trader.data.parquet_archive.httpx.Client", return_value=fake_client):
        url = rel.upload_from(archive_path)

    assert url.endswith("/eod_bars.parquet")
    assert calls[0][0] == "GET"
    assert calls[1] == ("DELETE", "https://api.github.com/repos/ami-souvik/quants/releases/assets/99")
    assert calls[2][0] == "POST"
    assert "name=eod_bars.parquet" in calls[2][1]


def test_execute_deterministic_screen_parquet_backend_skips_postgres_eod_bars(tmp_path: Path):
    from trader.orchestration.runner import _execute_deterministic_screen

    archive_path = tmp_path / "eod_bars.parquet"
    save_archive_df(normalize_archive_df(pd.DataFrame([_row("TCS", "2026-12-15", 3900.0)])), archive_path)

    settings = Settings(
        eod_store_backend="parquet",
        eod_archive_local_path=str(archive_path),
        is_mock=True,
    )
    rules = get_effective_rules(InvestorProfile())
    ledger = PaperTradingLedger.from_scratch("2026-12-15")
    fake_db = MagicMock()
    fake_db.get_corporate_action_cooldown_symbols.return_value = set()
    fake_runtime = MagicMock()
    fake_runtime.fetch_nifty_df.return_value = None

    _execute_deterministic_screen(
        trade_date_str="2026-12-15",
        trade_date=date(2026, 12, 15),
        rules=rules,
        ledger=ledger,
        runtime=fake_runtime,
        settings=settings,
        db=fake_db,
    )

    fake_db.get_eod_bars_range.assert_not_called()
    fake_db.upsert_eod_bars.assert_not_called()
