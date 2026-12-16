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

from trader.nse import get_nse_client

logger = logging.getLogger(__name__)

RestrictionStatus = Literal["RESTRICTED", "CLEAR", "UNKNOWN"]

_DAILY_CACHE: dict[str, set[str] | None] = {}


def _fetch_nse_surveillance_set() -> set[str] | None:
    """
    Attempt to fetch NSE ASM/GSM surveillance symbols via NSEClient.
    Returns a set of restricted uppercase symbols, or None if unreachable.
    """
    client = get_nse_client()
    restricted: set[str] = set()
    any_ok = False
    for fetcher in (client.fetch_asm_symbols, client.fetch_gsm_symbols):
        try:
            restricted |= fetcher()
            any_ok = True
        except Exception as exc:
            logger.warning("[restrictions] NSE surveillance fetch failed: %s", exc)
    return restricted if any_ok else None


def check_restriction_status(
    symbol: str,
    trade_date: str,
    *,
    fetch_fn=_fetch_nse_surveillance_set,
    series: str = "",
) -> RestrictionStatus:
    """
    Return 'RESTRICTED', 'CLEAR', or 'UNKNOWN' for `symbol` on `trade_date`.
    - BE (Trade-to-Trade) series is always entry-restricted ('RESTRICTED').
    - UNKNOWN fails closed for new entries (G3) without force-selling holdings.
    """
    if series.strip().upper() == "BE":
        return "RESTRICTED"

    sym = symbol.strip().upper()
    if trade_date not in _DAILY_CACHE:
        _DAILY_CACHE[trade_date] = fetch_fn()

    restricted_set = _DAILY_CACHE[trade_date]
    if restricted_set is None:
        return "UNKNOWN"
    return "RESTRICTED" if sym in restricted_set else "CLEAR"
