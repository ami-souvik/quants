"""
Purpose: Resilient HTTP client for NSE India public JSON/RSS endpoints.
Reads: https://www.nseindia.com/*
Writes: none.
Called by: trader/ingestion/{fii_dii,corporate_actions,restrictions}.py, trader/smoke_data.py
Docs: docs/09-modules.md
"""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_NSE_BASE = "https://www.nseindia.com"
_NSE_WARMUP_URL = f"{_NSE_BASE}/market-data/live-equity-market"
_NSE_ARCHIVES_BASE = "https://nsearchives.nseindia.com"


class BhavcopyBlockedError(RuntimeError):
    """Raised when NSE Archives returns 403/anti-bot block for Bhavcopy CSV."""

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


class NSEClient:
    """
    Replaces `nselib` with explicit connect/read timeouts, exponential-backoff
    retries, and automatic session cookie warm-up on NSE India endpoints.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
        backoff_base: float = 0.5,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._warmed_up = False

    def _new_client(self) -> httpx.Client:
        timeout = httpx.Timeout(connect=5.0, read=self.timeout_seconds, write=5.0, pool=5.0)
        return httpx.Client(
            follow_redirects=True,
            timeout=timeout,
            headers=dict(_DEFAULT_HEADERS),
        )

    def _warmup(self, client: httpx.Client) -> None:
        html_headers = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        for url in (_NSE_WARMUP_URL, _NSE_BASE):
            try:
                resp = client.get(url, headers=html_headers)
                if resp.status_code < 400 or client.cookies:
                    self._warmed_up = True
                    return
            except Exception as exc:
                logger.debug("[nse] Cookie warm-up failed on %s (continuing): %s", url, exc)

    def get_json(
        self,
        path_or_url: str,
        *,
        params: dict[str, Any] | None = None,
        client: httpx.Client | None = None,
    ) -> Any:
        """
        GET JSON from an NSE path (e.g. '/api/fiidiiTradeReact') or full URL
        with automatic cookie warm-up and retries on transient failures.
        """
        url = path_or_url if path_or_url.startswith("http") else f"{_NSE_BASE}{path_or_url}"
        owns_client = client is None
        http = client or self._new_client()
        last_exc: Exception | None = None

        try:
            if not self._warmed_up:
                self._warmup(http)

            for attempt in range(self.max_retries):
                try:
                    resp = http.get(url, params=params)
                    # Refresh NSE session cookies once on 401/403
                    if resp.status_code in (401, 403) and attempt < self.max_retries - 1:
                        logger.debug("[nse] HTTP %d on %s — refreshing cookies", resp.status_code, url)
                        self._warmup(http)
                        time.sleep(self.backoff_base * (2 ** attempt))
                        continue
                    resp.raise_for_status()
                    return resp.json()
                except Exception as exc:
                    last_exc = exc
                    if attempt < self.max_retries - 1:
                        time.sleep(self.backoff_base * (2 ** attempt))
            if last_exc:
                raise last_exc
        finally:
            if owns_client:
                http.close()

    # ── Domain endpoints (drop-in replacements for nselib) ────────────────────

    def fetch_fii_dii(self) -> list[dict[str, Any]]:
        """Fetch daily FII/FPI and DII trading activity from /api/fiidiiTradeReact."""
        data = self.get_json("/api/fiidiiTradeReact")
        return data if isinstance(data, list) else []

    def fetch_corporate_actions(self, from_date: str, to_date: str) -> list[dict[str, Any]]:
        """Fetch corporate actions between dd-mm-yyyy dates."""
        data = self.get_json(
            "/api/corporates-corporateActions",
            params={"index": "equities", "from_date": from_date, "to_date": to_date},
        )
        return data if isinstance(data, list) else []

    def fetch_asm_symbols(self) -> set[str]:
        """
        Fetch NSE Additional Surveillance Measure (ASM) symbols from /api/reportASM.
        Handles NSE's `{"longterm": {"data": [...]}, "shortterm": {"data": [...]}}`
        payload as well as flat `{"data": [...]}` or `[...]` fallbacks.
        """
        data = self.get_json("/api/reportASM")
        rows: list[dict[str, Any]] = []
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            if isinstance(data.get("data"), list):
                rows.extend(data["data"])
            for section in ("longterm", "shortterm"):
                bucket = data.get(section)
                if isinstance(bucket, dict) and isinstance(bucket.get("data"), list):
                    rows.extend(bucket["data"])
        return {str(r.get("symbol", "")).strip().upper() for r in rows if isinstance(r, dict) and r.get("symbol")}

    def fetch_gsm_symbols(self) -> set[str]:
        """
        Fetch NSE Graded Surveillance Measure (GSM) symbols from /api/reportGSM.
        NSE returns a top-level list `[{"symbol": ...}, ...]`; also tolerates `{"data": [...]}`.
        """
        data = self.get_json("/api/reportGSM")
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("data", []) if isinstance(data.get("data"), list) else []
        else:
            rows = []
        return {str(r.get("symbol", "")).strip().upper() for r in rows if isinstance(r, dict) and r.get("symbol")}

    def fetch_trading_holidays(self) -> list[dict[str, Any]]:
        """Fetch NSE capital market trading holidays."""
        data = self.get_json("/api/holiday-master", params={"type": "trading"})
        if isinstance(data, dict):
            cm = data.get("CM", [])
            return cm if isinstance(cm, list) else []
        return []

    def _download_bytes(
        self,
        url: str,
        *,
        accept: str,
        client: httpx.Client | None = None,
    ) -> tuple[bytes, str] | None:
        """
        Download raw bytes from `nsearchives.nseindia.com` with cookie warm-up and retries.
        Returns `(raw_bytes, sha256_hex)` on HTTP 200, `None` on HTTP 404,
        and raises `BhavcopyBlockedError` on HTTP 403.
        """
        owns_client = client is None
        http = client or self._new_client()
        last_exc: Exception | None = None

        try:
            if not self._warmed_up:
                self._warmup(http)

            for attempt in range(self.max_retries):
                try:
                    resp = http.get(url, headers={"Accept": accept})
                    if resp.status_code == 404:
                        return None
                    if resp.status_code == 403:
                        if attempt < self.max_retries - 1:
                            self._warmup(http)
                            time.sleep(self.backoff_base * (2 ** attempt))
                            continue
                        raise BhavcopyBlockedError(f"HTTP 403 blocked on {url}")
                    resp.raise_for_status()
                    content = resp.content
                    return content, hashlib.sha256(content).hexdigest()
                except BhavcopyBlockedError:
                    raise
                except Exception as exc:
                    last_exc = exc
                    if attempt < self.max_retries - 1:
                        time.sleep(self.backoff_base * (2 ** attempt))
            if last_exc:
                raise last_exc
            return None
        finally:
            if owns_client:
                http.close()

    def fetch_bhavcopy_csv(
        self,
        trade_date: date,
        *,
        client: httpx.Client | None = None,
    ) -> tuple[bytes, str] | None:
        """Download NSE `sec_bhavdata_full_{ddmmyyyy}.csv`."""
        date_str = trade_date.strftime("%d%m%Y")
        url = f"{_NSE_ARCHIVES_BASE}/products/content/sec_bhavdata_full_{date_str}.csv"
        return self._download_bytes(url, accept="text/csv,text/plain,*/*", client=client)

    def fetch_udiff_bhavcopy_zip(
        self,
        trade_date: date,
        *,
        client: httpx.Client | None = None,
    ) -> tuple[bytes, str] | None:
        """Download NSE UDiFF `BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip`."""
        date_str = trade_date.strftime("%Y%m%d")
        url = f"{_NSE_ARCHIVES_BASE}/content/cm/BhavCopy_NSE_CM_0_0_0_{date_str}_F_0000.csv.zip"
        return self._download_bytes(url, accept="application/zip,*/*", client=client)

    def fetch_mto_delivery_dat(
        self,
        trade_date: date,
        *,
        client: httpx.Client | None = None,
    ) -> tuple[bytes, str] | None:
        """Download NSE security-wise delivery file `MTO_{ddmmyyyy}.DAT`."""
        date_str = trade_date.strftime("%d%m%Y")
        url = f"{_NSE_ARCHIVES_BASE}/archives/equities/mto/MTO_{date_str}.DAT"
        return self._download_bytes(url, accept="text/plain,*/*", client=client)


def get_nse_client() -> NSEClient:
    """Return a configured NSEClient instance."""
    return NSEClient()
