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
_DAILY_META_CACHE: dict[str, tuple[str, str | None]] = {}


def _fetch_nse_surveillance_with_meta() -> tuple[set[str] | None, str, str | None]:
    """
    Attempt to fetch NSE ASM/GSM surveillance symbols via NSEClient.
    Returns (restricted_set_or_none, source_label, error_or_none).
    """
    client = get_nse_client()
    restricted: set[str] = set()
    any_ok = False
    errors: list[str] = []
    for label, fetcher in (("ASM", client.fetch_asm_symbols), ("GSM", client.fetch_gsm_symbols)):
        try:
            restricted |= fetcher()
            any_ok = True
        except Exception as exc:
            logger.warning("[restrictions] NSE %s surveillance fetch failed: %s", label, exc)
            errors.append(f"{label}: {exc}")
    if any_ok:
        return restricted, "nse_surveillance_api", ("; ".join(errors) if errors else None)
    return None, "nse_surveillance_api", ("; ".join(errors) if errors else "Surveillance lists unavailable")


def _fetch_nse_surveillance_set() -> set[str] | None:
    """
    Attempt to fetch NSE ASM/GSM surveillance symbols via NSEClient.
    Returns a set of restricted uppercase symbols, or None if unreachable.
    """
    restricted, _, _ = _fetch_nse_surveillance_with_meta()
    return restricted


def get_restriction_meta(trade_date: str, *, series: str = "") -> tuple[str, str | None]:
    """Return diagnostic `(source, error)` for the cached restriction lookup."""
    if series.strip().upper() == "BE":
        return "bhavcopy_series", None
    return _DAILY_META_CACHE.get(trade_date, ("nse_surveillance_api", None))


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
        if fetch_fn is _fetch_nse_surveillance_set:
            restricted_set, src, err = _fetch_nse_surveillance_with_meta()
            _DAILY_CACHE[trade_date] = restricted_set
            _DAILY_META_CACHE[trade_date] = (src, err)
        else:
            restricted_set = fetch_fn()
            _DAILY_CACHE[trade_date] = restricted_set
            _DAILY_META_CACHE[trade_date] = (
                "custom_fetch",
                "Surveillance fetch returned None" if restricted_set is None else None,
            )

    restricted_set = _DAILY_CACHE[trade_date]
    if restricted_set is None:
        return "UNKNOWN"
    return "RESTRICTED" if sym in restricted_set else "CLEAR"
