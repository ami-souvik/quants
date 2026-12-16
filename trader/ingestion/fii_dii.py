"""
Purpose: FII/DII daily institutional flow ingestion via internal NSEClient.
Reads: https://www.nseindia.com/api/fiidiiTradeReact (via trader/nse).
Writes: in-memory TTL cache.
Called by: trader/orchestration/runtime.py
Docs: docs/09-modules.md
"""
from __future__ import annotations

import logging
from datetime import date

from trader.nse import get_nse_client
from .cache import Cache

logger = logging.getLogger(__name__)

_CACHE_TTL = 23 * 3600  # 23 hours — same day re-use
C = Cache(_CACHE_TTL)

_EMPTY_FLOWS = {
    "fii_net_buy_cr": 0.0,
    "dii_net_buy_cr": 0.0,
    "date": "",
    "source": "unavailable",
}


def _parse_nse_rows(data: list[dict], trade_date: date) -> dict | None:
    """
    Parse NSE fiidiiTradeReact rows for `trade_date` (or latest available date).
    Handles both NSE's two-row category format (`category` + `netValue`) and
    flat single-row format (`netFII` / `netDII`).
    """
    if not data:
        return None

    target_dates = {
        trade_date.strftime("%d-%b-%Y").lower(),
        trade_date.strftime("%d-%m-%Y").lower(),
        trade_date.isoformat().lower(),
    }

    def _extract(rows: list[dict], source: str) -> dict | None:
        fii_net = 0.0
        dii_net = 0.0
        matched = False

        for row in rows:
            cat = str(row.get("category", "")).strip().upper()
            if cat:
                val = float(row.get("netValue") or 0)
                if "FII" in cat or "FPI" in cat:
                    fii_net = val
                    matched = True
                elif "DII" in cat:
                    dii_net = val
                    matched = True
            elif any(k in row for k in ("netFII", "FII_NET", "netDII", "DII_NET")):
                fii_net = float(row.get("netFII", row.get("FII_NET", 0)) or 0)
                dii_net = float(row.get("netDII", row.get("DII_NET", 0)) or 0)
                matched = True

        if not matched:
            return None
        return {
            "fii_net_buy_cr": round(fii_net, 2),
            "dii_net_buy_cr": round(dii_net, 2),
            "date": trade_date.isoformat(),
            "source": source,
        }

    exact_rows = [
        r for r in data
        if str(r.get("date", r.get("Date", ""))).strip().lower() in target_dates
    ]
    if exact_rows:
        parsed = _extract(exact_rows, "nse_api")
        if parsed is not None:
            return parsed

    # Fall back to latest available date group in response
    latest_date = str(data[0].get("date", data[0].get("Date", ""))).strip().lower()
    latest_rows = [
        r for r in data
        if str(r.get("date", r.get("Date", ""))).strip().lower() == latest_date
    ] or data
    return _extract(latest_rows, "nse_api_latest")


def _try_nse_direct(trade_date: date) -> dict | None:
    """Fetch FII/DII data from NSE using the resilient NSEClient."""
    try:
        data = get_nse_client().fetch_fii_dii()
        return _parse_nse_rows(data, trade_date)
    except Exception as e:
        logger.warning("NSE direct FII/DII fetch failed for %s: %s", trade_date, e)
        return None


def fetch_fii_dii_flows(trade_date: date) -> dict:
    """
    Return FII/DII net buy/sell data for the given trading date.

    Result keys:
      fii_net_buy_cr (float): FII net buy in ₹ crore (negative = net sell)
      dii_net_buy_cr (float): DII net buy in ₹ crore
      date (str): ISO date string
      source (str): data source identifier

    Falls back to zeros if NSE is unreachable.
    """
    cache_key = f"fii_dii:{trade_date.isoformat()}"
    cached = C._get(cache_key)
    if cached is not None:
        logger.debug("FII/DII cache hit for %s", trade_date)
        return cached

    result = _try_nse_direct(trade_date)
    if result is None:
        logger.warning("NSE FII/DII fetch failed for %s; using zero placeholder", trade_date)
        result = {**_EMPTY_FLOWS, "date": trade_date.isoformat()}

    C._set(cache_key, result)
    logger.info(
        "FII/DII for %s: FII ₹%.0f cr, DII ₹%.0f cr (source: %s)",
        trade_date, result["fii_net_buy_cr"], result["dii_net_buy_cr"], result["source"],
    )
    return result
