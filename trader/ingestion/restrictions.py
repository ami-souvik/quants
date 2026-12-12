"""
Purpose: Fetch and cache NSE ASM/GSM/T2T surveillance restriction status.
Reads: NSE surveillance endpoints (or mock in IS_MOCK=true).
Writes: in-memory daily cache.
Called by: trader/orchestration/steps/exits_step.py, trader/orchestration/steps/decide.py
Docs: docs/04-autopilot-gate.md, docs/09-modules.md
"""
from __future__ import annotations

import logging
from typing import Literal

import httpx

from trader.config.settings import get_settings

logger = logging.getLogger(__name__)

RestrictionStatus = Literal["RESTRICTED", "CLEAR", "UNKNOWN"]

_DAILY_CACHE: dict[str, set[str] | None] = {}


def _fetch_nse_surveillance_set() -> set[str] | None:
    """
    Attempt to fetch NSE ASM/GSM surveillance symbols.
    Returns a set of restricted uppercase symbols, or None if unreachable.
    """
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Referer": "https://www.nseindia.com/",
    }
    restricted: set[str] = set()
    urls = [
        "https://www.nseindia.com/api/report-asm?index=equities",
        "https://www.nseindia.com/api/report-gsm?index=equities",
    ]
    any_ok = False
    try:
        with httpx.Client(timeout=5.0, headers=headers, follow_redirects=True) as client:
            for url in urls:
                resp = client.get(url)
                if resp.status_code == 200:
                    any_ok = True
                    data = resp.json()
                    rows = data.get("data", []) if isinstance(data, dict) else []
                    for row in rows:
                        sym = str(row.get("symbol", "")).strip().upper()
                        if sym:
                            restricted.add(sym)
    except Exception as exc:
        logger.warning("[restrictions] NSE ASM/GSM fetch failed: %s", exc)
        return None

    return restricted if any_ok else None


def check_restriction_status(
    symbol: str,
    trade_date: str,
    *,
    fetch_fn=_fetch_nse_surveillance_set,
) -> RestrictionStatus:
    """
    Return 'RESTRICTED', 'CLEAR', or 'UNKNOWN' for `symbol` on `trade_date`.
    UNKNOWN fails closed for new entries (G3) without force-selling holdings.
    """
    if get_settings().is_mock:
        return "CLEAR"

    sym = symbol.strip().upper()
    if trade_date not in _DAILY_CACHE:
        _DAILY_CACHE[trade_date] = fetch_fn()

    restricted_set = _DAILY_CACHE[trade_date]
    if restricted_set is None:
        return "UNKNOWN"
    return "RESTRICTED" if sym in restricted_set else "CLEAR"
