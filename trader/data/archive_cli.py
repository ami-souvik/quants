"""
CLI for building, exporting, inspecting, and uploading the rolling Parquet EOD archive.

Examples:
    # Export existing Postgres `eod_bars` directly into Parquet (no NSE re-fetch)
    .venv/bin/python -m trader.data.archive_cli --from-postgres --upload

    # Backfill missing full-EQ sessions from NSE straight into Parquet
    .venv/bin/python -m trader.data.archive_cli --sessions 520 --upload

    # Inspect local archive stats
    .venv/bin/python -m trader.data.archive_cli --info
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from trader.config.screen import ScreenConfig
from trader.config.settings import get_settings
from trader.data.backfill_bhavcopy import plan_backfill_dates
from trader.data.eod_store import fetch_full_eq_day
from trader.data.parquet_archive import (
    build_release_archive_from_settings,
    get_archive_distinct_dates,
    ingest_rows_into_archive_df,
    load_archive_df,
    normalize_archive_df,
    prune_archive_df,
    save_archive_df,
)
from trader.discovery.calendar import is_nse_holiday
from trader.logging_config import setup_logging
from trader.nse import BhavcopyBlockedError, get_nse_client

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def _print_info(df: pd.DataFrame, path: Path) -> None:
    size_mb = (path.stat().st_size / (1024.0 * 1024.0)) if path.exists() else 0.0
    dates = get_archive_distinct_dates(df, limit=10000)
    n_syms = int(df["symbol"].nunique()) if not df.empty else 0
    date_range = f"{dates[0]} -> {dates[-1]}" if dates else "empty"
    print(
        f"Archive: {path} | size={size_mb:.2f} MB | rows={len(df):,} | "
        f"sessions={len(dates)} ({date_range}) | symbols={n_syms}"
    )


def export_from_postgres(path: Path, *, max_sessions: int) -> pd.DataFrame:
    from trader.storage import postgres as db

    dates = db.get_eod_distinct_dates(limit=max_sessions + 30)
    if not dates:
        logger.warning("[archive_cli] No rows found in Postgres eod_bars.")
        return load_archive_df(path)
    start_date = dates[-max_sessions] if len(dates) > max_sessions else dates[0]
    end_date = dates[-1]
    logger.info("[archive_cli] Exporting Postgres eod_bars %s -> %s…", start_date, end_date)
    raw_rows = db.get_eod_bars_range(start_date, end_date)
    df = prune_archive_df(normalize_archive_df(pd.DataFrame(raw_rows)), max_sessions=max_sessions)
    save_archive_df(df, path, max_sessions=max_sessions)
    return df


def backfill_to_parquet(
    path: Path,
    *,
    end_date: str,
    sessions: int,
    max_sessions: int,
    sleep_seconds: float,
) -> pd.DataFrame:
    cfg = ScreenConfig()
    client = get_nse_client()
    df = load_archive_df(path)
    existing = set(get_archive_distinct_dates(df, up_to_date=end_date, limit=sessions + 200))
    planned = plan_backfill_dates(end_date, sessions, existing, is_holiday_fn=is_nse_holiday)

    logger.info(
        "[archive_cli] Planned %d missing sessions out of %d ending %s (%d already in %s)",
        len(planned), sessions, end_date, len(existing), path,
    )

    ingested = 0
    skipped = 0
    ca_total = 0
    new_http = getattr(client, "_new_client", None)
    shared_http = new_http() if callable(new_http) else None
    try:
        for idx, dt in enumerate(planned, start=1):
            ds = dt.isoformat()
            try:
                rows = fetch_full_eq_day(dt, client=client, shared_http=shared_http)
            except BhavcopyBlockedError as exc:
                logger.warning("[archive_cli] Blocked on %s: %s — stopping (checkpoint saved)", ds, exc)
                break
            except Exception as exc:
                logger.warning("[archive_cli] Failed on %s (skipping): %s", ds, exc)
                skipped += 1
                continue

            if not rows:
                skipped += 1
            else:
                df, ca_evs = ingest_rows_into_archive_df(df, ds, rows, config=cfg)
                ingested += 1
                ca_total += len(ca_evs)

            # Checkpoint every 25 sessions so interrupted backfills resume cleanly
            if idx % 25 == 0 or idx == len(planned):
                df = prune_archive_df(df, max_sessions=max_sessions)
                save_archive_df(df, path, max_sessions=max_sessions)
                logger.info(
                    "[archive_cli] Progress %d/%d | ingested=%d skipped=%d ca=%d latest=%s",
                    idx, len(planned), ingested, skipped, ca_total, ds,
                )

            if sleep_seconds > 0 and idx < len(planned):
                time.sleep(sleep_seconds)
    finally:
        if shared_http is not None:
            shared_http.close()

    df = prune_archive_df(df, max_sessions=max_sessions)
    save_archive_df(df, path, max_sessions=max_sessions)
    return df


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage rolling Parquet full-EQ EOD archive.")
    parser.add_argument("--path", default="", help="Local Parquet path (default: EOD_ARCHIVE_LOCAL_PATH)")
    parser.add_argument("--from-postgres", action="store_true", help="Export existing Postgres eod_bars to Parquet")
    parser.add_argument("--sessions", type=int, default=0, help="Backfill N missing trading sessions from NSE")
    parser.add_argument("--end-date", default="", help="End date YYYY-MM-DD (default: today IST)")
    parser.add_argument("--max-sessions", type=int, default=0, help="Rolling retention limit (default: EOD_ARCHIVE_MAX_SESSIONS)")
    parser.add_argument("--sleep", type=float, default=0.5, help="Sleep seconds between NSE requests")
    parser.add_argument("--upload", action="store_true", help="Upload Parquet file to configured GitHub Release")
    parser.add_argument("--info", action="store_true", help="Print local archive summary")
    args = parser.parse_args()

    setup_logging()
    settings = get_settings()
    path = Path(args.path or settings.eod_archive_local_path)
    max_sessions = args.max_sessions or settings.eod_archive_max_sessions
    end_date = args.end_date or datetime.now(IST).date().isoformat()

    df: pd.DataFrame | None = None
    if args.from_postgres:
        df = export_from_postgres(path, max_sessions=max_sessions)
    elif args.sessions > 0:
        df = backfill_to_parquet(
            path,
            end_date=end_date,
            sessions=args.sessions,
            max_sessions=max_sessions,
            sleep_seconds=args.sleep,
        )
    else:
        df = load_archive_df(path)

    _print_info(df, path)

    if args.upload:
        rel = build_release_archive_from_settings(settings)
        if rel is None or not rel.is_configured:
            logger.error(
                "[archive_cli] Upload requires EOD_ARCHIVE_REPO (or GITHUB_REPOSITORY) and "
                "EOD_ARCHIVE_TOKEN (or GITHUB_TOKEN)."
            )
            return 1
        url = rel.upload_from(path)
        print(f"Uploaded to: {url}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
