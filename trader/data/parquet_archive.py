"""
Single rolling Parquet EOD archive (`eod_bars.parquet`) backed by a GitHub Release asset.

Stores full-market NSE EQ-series history (default 520 trading sessions, ~2 years) in one
zstd-compressed Parquet file (~20-25 MB) instead of filling Supabase Postgres with ~500K-1M rows.
Supports local-only usage, atomic writes, corporate-action back-adjustment in pandas,
and authenticated GitHub Release download/replace uploads via `httpx`.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable

import httpx
import numpy as np
import pandas as pd

from trader.config.screen import ScreenConfig
from trader.data.eod_store import (
    CorporateActionEvent,
    EodSyncResult,
    candidate_trading_dates_for_gap_fill,
    detect_corporate_actions,
    fetch_full_eq_day,
)
from trader.discovery.calendar import is_nse_holiday
from trader.nse import BhavcopyBlockedError, NSEClient, get_nse_client

logger = logging.getLogger(__name__)

ARCHIVE_COLUMNS: tuple[str, ...] = (
    "symbol",
    "date",
    "series",
    "open",
    "high",
    "low",
    "close",
    "prev_close",
    "volume",
    "traded_value",
    "delivery_pct",
    "isin",
)

_GITHUB_API_BASE = "https://api.github.com"


def _empty_archive_df() -> pd.DataFrame:
    return pd.DataFrame({
        "symbol": pd.Series(dtype="string"),
        "date": pd.Series(dtype="string"),
        "series": pd.Series(dtype="string"),
        "open": pd.Series(dtype="float64"),
        "high": pd.Series(dtype="float64"),
        "low": pd.Series(dtype="float64"),
        "close": pd.Series(dtype="float64"),
        "prev_close": pd.Series(dtype="float64"),
        "volume": pd.Series(dtype="int64"),
        "traded_value": pd.Series(dtype="float64"),
        "delivery_pct": pd.Series(dtype="float64"),
        "isin": pd.Series(dtype="string"),
    })


def normalize_archive_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Normalize schema, dtypes, deduplicate on `(symbol, date)`, and sort ascending."""
    if df is None or df.empty:
        return _empty_archive_df()

    out = df.copy()
    for col in ARCHIVE_COLUMNS:
        if col not in out.columns:
            out[col] = np.nan if col in ("prev_close", "traded_value", "delivery_pct") else None

    out = out[list(ARCHIVE_COLUMNS)].copy()
    out["symbol"] = out["symbol"].astype("string").str.strip().str.upper()
    out["date"] = out["date"].astype("string").str.strip().str.slice(0, 10)
    out["series"] = out["series"].fillna("EQ").astype("string").str.strip().str.upper()
    out["isin"] = out["isin"].astype("string").str.strip().str.upper()
    out.loc[out["isin"] == "", "isin"] = pd.NA

    for col in ("open", "high", "low", "close", "prev_close", "traded_value", "delivery_pct"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")

    out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0).round().astype("int64")

    # Fill missing traded_value defensively from close * volume
    tv_missing = out["traded_value"].isna() & out["close"].notna()
    out.loc[tv_missing, "traded_value"] = (
        out.loc[tv_missing, "close"] * out.loc[tv_missing, "volume"]
    ).round(4)

    out = out.dropna(subset=["symbol", "date", "open", "high", "low", "close"])
    out = out[(out["symbol"] != "") & (out["date"] != "")]
    out = out.drop_duplicates(subset=["symbol", "date"], keep="last")
    out = out.sort_values(["symbol", "date"], ascending=True).reset_index(drop=True)
    return out


def prune_archive_df(df: pd.DataFrame, max_sessions: int = 520) -> pd.DataFrame:
    """Keep only the most recent `max_sessions` distinct trading dates."""
    if df.empty or max_sessions <= 0:
        return df if df.empty else _empty_archive_df()
    dates = sorted(df["date"].dropna().astype(str).unique().tolist())
    if len(dates) <= max_sessions:
        return df
    cutoff = dates[-max_sessions]
    return df[df["date"] >= cutoff].reset_index(drop=True)


def load_archive_df(path: str | Path) -> pd.DataFrame:
    """Load `eod_bars.parquet` from disk; returns an empty normalized frame if missing."""
    p = Path(path)
    if not p.exists():
        return _empty_archive_df()
    raw = pd.read_parquet(p, engine="pyarrow")
    return normalize_archive_df(raw)


def save_archive_df(
    df: pd.DataFrame,
    path: str | Path,
    *,
    max_sessions: int | None = None,
    compression: str = "zstd",
) -> Path:
    """Normalize, optionally prune, and atomically write Parquet archive to disk."""
    norm = normalize_archive_df(df)
    if max_sessions is not None:
        norm = prune_archive_df(norm, max_sessions=max_sessions)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    norm.to_parquet(tmp, engine="pyarrow", compression=compression, index=False)
    os.replace(tmp, target)
    return target


def get_archive_distinct_dates(
    df: pd.DataFrame,
    *,
    up_to_date: str | None = None,
    limit: int = 600,
) -> list[str]:
    """Return chronological distinct trading dates stored in the Parquet DataFrame."""
    if df.empty:
        return []
    sub = df["date"].dropna().astype(str)
    if up_to_date:
        sub = sub[sub <= up_to_date]
    dates = sorted(sub.unique().tolist())
    return dates[-limit:] if limit > 0 else dates


def get_archive_prev_closes(df: pd.DataFrame, before_date: str) -> dict[str, float]:
    """Return `{symbol: close}` for each symbol's latest session strictly before `before_date`."""
    if df.empty:
        return {}
    prior = df[df["date"] < before_date]
    if prior.empty:
        return {}
    latest = prior.sort_values("date").groupby("symbol", as_index=False).last()
    return {
        str(row.symbol).upper(): float(row.close)
        for row in latest.itertuples(index=False)
        if pd.notna(row.close)
    }


def back_adjust_archive_df(
    df: pd.DataFrame,
    symbol: str,
    ex_date: str,
    factor: float,
) -> pd.DataFrame:
    """Vectorized back-adjustment of OHLC/prev_close/volume strictly before `ex_date`."""
    if df.empty or factor <= 0:
        return df
    out = df.copy()
    mask = (out["symbol"] == symbol.upper()) & (out["date"] < ex_date)
    if not mask.any():
        return out
    for col in ("open", "high", "low", "close"):
        out.loc[mask, col] = (out.loc[mask, col] * factor).round(4)
    pc_mask = mask & out["prev_close"].notna()
    if pc_mask.any():
        out.loc[pc_mask, "prev_close"] = (out.loc[pc_mask, "prev_close"] * factor).round(4)
    out.loc[mask, "volume"] = (out.loc[mask, "volume"] / factor).round().astype("int64")
    return out


def ingest_rows_into_archive_df(
    df: pd.DataFrame,
    trade_date: str,
    rows: list[dict[str, Any]],
    *,
    config: ScreenConfig | None = None,
) -> tuple[pd.DataFrame, list[CorporateActionEvent]]:
    """
    Detect splits/bonuses against the archive's prior closes, back-adjust earlier rows,
    and append `rows` for `trade_date`.
    """
    if not rows:
        return df, []
    cfg = config or ScreenConfig()
    prev_closes = get_archive_prev_closes(df, trade_date)
    ca_events = detect_corporate_actions(
        prev_closes,
        rows,
        trade_date,
        diff_threshold=cfg.corporate_action_diff_threshold,
    )
    updated = df
    for ev in ca_events:
        updated = back_adjust_archive_df(updated, ev.symbol, ev.date, ev.factor)
        logger.info(
            "[parquet_archive] Corporate action %s on %s: factor=%.4f (stored=%.2f vs prev_close=%.2f)",
            ev.symbol, ev.date, ev.factor, ev.stored_prev_close, ev.bhavcopy_prev_close,
        )

    incoming = normalize_archive_df(pd.DataFrame(rows))
    if updated.empty:
        return incoming, ca_events
    merged = normalize_archive_df(pd.concat([updated, incoming], ignore_index=True))
    return merged, ca_events


def filter_archive_range(
    df: pd.DataFrame,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """Return archive slice with `start_date <= date <= end_date`."""
    if df.empty:
        return _empty_archive_df()
    sub = df[(df["date"] >= start_date) & (df["date"] <= end_date)].copy()
    return sub.sort_values(["symbol", "date"], ascending=True).reset_index(drop=True)


class GitHubReleaseArchive:
    """Read/write a single rolling Parquet asset on a GitHub Release."""

    def __init__(
        self,
        *,
        repo: str,
        tag: str = "eod-archive",
        asset_name: str = "eod_bars.parquet",
        token: str = "",
        timeout: float = 120.0,
    ) -> None:
        self.repo = repo.strip()
        self.tag = tag.strip()
        self.asset_name = asset_name.strip()
        self.token = token.strip()
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.repo and self.tag and self.asset_name and self.token)

    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        hdrs = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "quants-eod-archive/1.0",
        }
        if self.token:
            hdrs["Authorization"] = f"Bearer {self.token}"
        return hdrs

    def _request_with_retry(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = client.request(method, url, **kwargs)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.0 * (2 ** attempt))
                    continue
                return resp
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.0 * (2 ** attempt))
        if last_exc:
            raise last_exc
        raise RuntimeError(f"GitHub API request failed: {method} {url}")

    def _get_release_by_tag(self, client: httpx.Client) -> dict[str, Any] | None:
        url = f"{_GITHUB_API_BASE}/repos/{self.repo}/releases/tags/{self.tag}"
        resp = self._request_with_retry(client, "GET", url, headers=self._headers())
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def _ensure_release(self, client: httpx.Client) -> dict[str, Any]:
        existing = self._get_release_by_tag(client)
        if existing is not None:
            return existing
        url = f"{_GITHUB_API_BASE}/repos/{self.repo}/releases"
        payload = {
            "tag_name": self.tag,
            "name": "Rolling Full-EQ EOD Archive",
            "body": "Automated rolling Parquet archive of full NSE EQ-series daily Bhavcopy bars.",
            "draft": False,
            "prerelease": False,
        }
        resp = self._request_with_retry(client, "POST", url, headers=self._headers(), json=payload)
        resp.raise_for_status()
        return resp.json()

    def download_to(self, dest_path: str | Path) -> bool:
        """
        Download the Parquet asset from the GitHub Release to `dest_path`.
        Returns False when release or asset does not exist yet (first bootstrap).
        """
        if not self.repo or not self.tag:
            return False
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".dl")

        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            release = self._get_release_by_tag(client)
            if not release:
                logger.info("[parquet_archive] Release %s not found on %s (starting fresh)", self.tag, self.repo)
                return False
            asset = next(
                (a for a in release.get("assets", []) if a.get("name") == self.asset_name),
                None,
            )
            if not asset:
                logger.info("[parquet_archive] Asset %s not found on release %s", self.asset_name, self.tag)
                return False

            asset_url = f"{_GITHUB_API_BASE}/repos/{self.repo}/releases/assets/{asset['id']}"
            with client.stream("GET", asset_url, headers=self._headers(accept="application/octet-stream")) as resp:
                resp.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_bytes():
                        fh.write(chunk)

        os.replace(tmp, target)
        size_mb = target.stat().st_size / (1024.0 * 1024.0)
        logger.info("[parquet_archive] Downloaded %s (%.2f MB) from %s@%s", self.asset_name, size_mb, self.repo, self.tag)
        return True

    def upload_from(self, src_path: str | Path) -> str:
        """Replace the Parquet asset on the GitHub Release and return its download URL."""
        if not self.is_configured:
            raise ValueError("GitHubReleaseArchive requires repo, tag, asset_name, and token to upload.")
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"Parquet archive not found: {src}")

        data = src.read_bytes()
        with httpx.Client(timeout=self.timeout) as client:
            release = self._ensure_release(client)
            for asset in release.get("assets", []):
                if asset.get("name") == self.asset_name:
                    del_url = f"{_GITHUB_API_BASE}/repos/{self.repo}/releases/assets/{asset['id']}"
                    del_resp = self._request_with_retry(client, "DELETE", del_url, headers=self._headers())
                    if del_resp.status_code not in (200, 204, 404):
                        del_resp.raise_for_status()

            upload_template = str(release["upload_url"]).split("{", 1)[0]
            upload_url = f"{upload_template}?name={self.asset_name}"
            up_resp = self._request_with_retry(
                client,
                "POST",
                upload_url,
                headers=self._headers(accept="application/vnd.github+json") | {"Content-Type": "application/octet-stream"},
                content=data,
            )
            up_resp.raise_for_status()
            uploaded = up_resp.json()
            dl_url = str(uploaded.get("browser_download_url", ""))
            logger.info(
                "[parquet_archive] Uploaded %s (%.2f MB) to %s@%s",
                self.asset_name,
                len(data) / (1024.0 * 1024.0),
                self.repo,
                self.tag,
            )
            return dl_url


def build_release_archive_from_settings(settings: Any) -> GitHubReleaseArchive | None:
    """Construct a `GitHubReleaseArchive` from Settings + CI environment variables."""
    repo = (getattr(settings, "eod_archive_repo", "") or os.environ.get("GITHUB_REPOSITORY", "")).strip()
    token = (getattr(settings, "eod_archive_token", "") or os.environ.get("GITHUB_TOKEN", "")).strip()
    tag = (getattr(settings, "eod_archive_release_tag", "eod-archive") or "eod-archive").strip()
    asset = (getattr(settings, "eod_archive_asset_name", "eod_bars.parquet") or "eod_bars.parquet").strip()
    if not repo:
        return None
    return GitHubReleaseArchive(repo=repo, tag=tag, asset_name=asset, token=token)


def sync_eod_archive_daily(
    trade_date: str,
    *,
    local_path: str | Path = "data/eod_bars.parquet",
    max_sessions: int = 520,
    release_client: GitHubReleaseArchive | None = None,
    db: Any = None,
    nse_client: NSEClient | None = None,
    config: ScreenConfig | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
    sleep_seconds: float = 0.5,
    persist: bool = True,
) -> tuple[pd.DataFrame, EodSyncResult]:
    """
    Sync full-EQ Bhavcopy into the single rolling Parquet archive (with GitHub Release
    download/upload when configured). Writes zero raw `eod_bars` rows to Postgres.
    """
    cfg = config or ScreenConfig()
    client = nse_client or get_nse_client()
    path = Path(local_path)
    res = EodSyncResult(trade_date=trade_date)

    if release_client is not None and release_client.repo:
        try:
            release_client.download_to(path)
        except Exception as exc:
            logger.warning("[parquet_archive] Download failed (using local file if present): %s", exc)

    df = load_archive_df(path)
    existing = set(get_archive_distinct_dates(df, up_to_date=trade_date, limit=30))
    to_fetch = candidate_trading_dates_for_gap_fill(
        trade_date,
        existing,
        max_gap_sessions=cfg.daily_gap_fill_sessions,
        is_holiday_fn=is_holiday_fn,
    )
    if trade_date in existing:
        res.target_ready = True
        res.skipped_existing_dates.append(trade_date)

    new_http = getattr(client, "_new_client", None)
    shared_http = new_http() if callable(new_http) else None
    changed = False
    try:
        for idx, dt in enumerate(to_fetch):
            ds = dt.isoformat()
            try:
                rows = fetch_full_eq_day(dt, client=client, shared_http=shared_http)
            except BhavcopyBlockedError as exc:
                logger.warning("[parquet_archive] Blocked fetching %s: %s", ds, exc)
                res.blocked = True
                res.missing_dates.append(ds)
                break
            except Exception as exc:
                logger.warning("[parquet_archive] Error fetching %s: %s", ds, exc)
                res.missing_dates.append(ds)
                continue

            if not rows:
                res.missing_dates.append(ds)
                continue

            df, ca_evs = ingest_rows_into_archive_df(df, ds, rows, config=cfg)
            changed = True
            res.ingested_dates.append(ds)
            res.corporate_actions.extend(ca_evs)
            if ca_evs and db is not None and hasattr(db, "insert_corporate_action_events"):
                try:
                    db.insert_corporate_action_events([ev.as_dict() for ev in ca_evs])
                except Exception as exc:
                    logger.warning("[parquet_archive] Could not persist corporate action events: %s", exc)
            if ds == trade_date:
                res.target_ready = True

            if sleep_seconds > 0 and idx < len(to_fetch) - 1:
                time.sleep(sleep_seconds)
    finally:
        if shared_http is not None:
            shared_http.close()

    df = prune_archive_df(df, max_sessions=max_sessions)

    if changed and persist:
        save_archive_df(df, path, max_sessions=max_sessions)
        if release_client is not None and release_client.is_configured:
            try:
                release_client.upload_from(path)
            except Exception as exc:
                logger.warning("[parquet_archive] Upload to GitHub Release failed: %s", exc)

    if path.exists():
        res.table_size_mb = round(path.stat().st_size / (1024.0 * 1024.0), 2)
    return df, res
