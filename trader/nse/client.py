"""
Purpose: Resilient HTTP client for NSE India public JSON/RSS endpoints.
Reads: https://www.nseindia.com/*
Writes: none.
Called by: trader/ingestion/{fii_dii,corporate_actions,restrictions}.py, trader/smoke_data.py
Docs: docs/09-modules.md
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_NSE_BASE = "https://www.nseindia.com"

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
        try:
            client.get(_NSE_BASE)
            self._warmed_up = True
        except Exception as exc:
            logger.debug("[nse] Cookie warm-up failed (continuing): %s", exc)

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
        """Fetch NSE Additional Surveillance Measure (ASM) symbols."""
        data = self.get_json("/api/report-asm", params={"index": "equities"})
        rows = data.get("data", []) if isinstance(data, dict) else []
        return {str(r.get("symbol", "")).strip().upper() for r in rows if r.get("symbol")}

    def fetch_gsm_symbols(self) -> set[str]:
        """Fetch NSE Graded Surveillance Measure (GSM) symbols."""
        data = self.get_json("/api/report-gsm", params={"index": "equities"})
        rows = data.get("data", []) if isinstance(data, dict) else []
        return {str(r.get("symbol", "")).strip().upper() for r in rows if r.get("symbol")}

    def fetch_trading_holidays(self) -> list[dict[str, Any]]:
        """Fetch NSE capital market trading holidays."""
        data = self.get_json("/api/holiday-master", params={"type": "trading"})
        if isinstance(data, dict):
            cm = data.get("CM", [])
            return cm if isinstance(cm, list) else []
        return []


def get_nse_client() -> NSEClient:
    """Return a configured NSEClient instance."""
    return NSEClient()
