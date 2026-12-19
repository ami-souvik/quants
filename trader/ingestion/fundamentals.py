"""
Company fundamentals ingestion via yfinance `.info` with a 7-day cache.

Returns normalized fundamental ratios for FundamentalsAgent:
  - pe_ratio            (trailingPE, falling back to forwardPE)
  - pb_ratio            (priceToBook)
  - roe                 (returnOnEquity * 100, percent)
  - debt_equity         (debtToEquity / 100, ratio — yfinance reports % e.g. 45.2 -> 0.45)
  - revenue_growth_yoy  (revenueGrowth * 100, percent)
  - promoter_holding_pct (heldPercentInsiders * 100, percent — labeled as insider/promoter proxy)
  - market_cap_cr       (marketCap / 1e7, INR crore)
  - source              ("yfinance" | "unavailable")
  - as_of_date          (ISO date when fetched)
  - data_staleness_days (days between as_of_date and trade_date)

Never raises: returns {} on failure so agents fall back gracefully.
"""
from __future__ import annotations

import logging
import math
from datetime import date, datetime, timezone
from typing import Any

from trader.ingestion.cache import Cache

logger = logging.getLogger(__name__)

_FUNDAMENTALS_CACHE_TTL = 7 * 24 * 3600  # 7 days (ratios change quarterly)
C_FUND = Cache(ttl=_FUNDAMENTALS_CACHE_TTL)


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def parse_yfinance_fundamentals(
    info: dict[str, Any] | None,
    *,
    fetched_date: str | None = None,
    trade_date: str | None = None,
) -> dict[str, Any]:
    """
    Pure mapper converting a yfinance `Ticker.info` dict into our normalized
    `known_fundamentals` dict. Returns {} if no meaningful ratios are present.
    """
    if not isinstance(info, dict) or not info:
        return {}

    pe = _num(info.get("trailingPE")) or _num(info.get("forwardPE"))
    pb = _num(info.get("priceToBook"))
    roe_raw = _num(info.get("returnOnEquity"))
    roe = round(roe_raw * 100.0, 2) if roe_raw is not None else None
    de_raw = _num(info.get("debtToEquity"))
    # yfinance reports debtToEquity as percentage (e.g. 42.5 means 0.425x)
    de = round(de_raw / 100.0, 2) if de_raw is not None else None
    rev_raw = _num(info.get("revenueGrowth"))
    rev_yoy = round(rev_raw * 100.0, 2) if rev_raw is not None else None
    insiders_raw = _num(info.get("heldPercentInsiders"))
    promoter_proxy = round(insiders_raw * 100.0, 2) if insiders_raw is not None else None
    mcap_raw = _num(info.get("marketCap"))
    mcap_cr = round(mcap_raw / 1e7, 2) if mcap_raw is not None else None

    core_values = (pe, pb, roe, de, rev_yoy, promoter_proxy)
    if all(v is None for v in core_values):
        return {}

    as_of = fetched_date or datetime.now(tz=timezone.utc).date().isoformat()
    staleness_days = 0
    if trade_date:
        try:
            staleness_days = max(0, (date.fromisoformat(trade_date[:10]) - date.fromisoformat(as_of[:10])).days)
        except ValueError:
            staleness_days = 0

    out: dict[str, Any] = {
        "source": "yfinance",
        "as_of_date": as_of,
        "data_staleness_days": staleness_days,
    }
    if pe is not None:
        out["pe_ratio"] = round(pe, 2)
    if pb is not None:
        out["pb_ratio"] = round(pb, 2)
    if roe is not None:
        out["roe"] = roe
    if de is not None:
        out["debt_equity"] = de
    if rev_yoy is not None:
        out["revenue_growth_yoy"] = rev_yoy
    if promoter_proxy is not None:
        out["promoter_holding_pct"] = promoter_proxy
        out["promoter_holding_note"] = "insider holding proxy (yfinance heldPercentInsiders)"
    if mcap_cr is not None:
        out["market_cap_cr"] = mcap_cr
    return out


def fetch_fundamentals(symbol: str, trade_date: str | None = None) -> dict[str, Any]:
    """
    Fetch cached NSE company fundamentals via `yfinance.Ticker(f'{symbol}.NS').info`.
    Never raises — returns {} when unavailable or on network errors.
    """
    sym = symbol.strip().upper().removesuffix(".NS").removesuffix(".BO")
    if not sym:
        return {}

    cache_key = f"fundamentals:{sym}"
    cached = C_FUND._get(cache_key)
    if isinstance(cached, dict):
        result = dict(cached)
        if trade_date and result.get("as_of_date"):
            try:
                result["data_staleness_days"] = max(
                    0,
                    (date.fromisoformat(trade_date[:10]) - date.fromisoformat(str(result["as_of_date"])[:10])).days,
                )
            except ValueError:
                pass
        logger.debug("[fundamentals_fetch][%s] Cache hit", sym)
        return result

    try:
        import yfinance as yf

        info = yf.Ticker(f"{sym}.NS").info
        parsed = parse_yfinance_fundamentals(info, trade_date=trade_date)
    except Exception as exc:
        logger.warning("[fundamentals_fetch][%s] yfinance lookup failed: %s", sym, exc)
        return {}

    if parsed:
        C_FUND._set(cache_key, parsed)
        logger.info(
            "[fundamentals_fetch][%s] Loaded: PE=%s PB=%s ROE=%s D/E=%s RevYoY=%s Insider=%s",
            sym,
            parsed.get("pe_ratio", "N/A"),
            parsed.get("pb_ratio", "N/A"),
            parsed.get("roe", "N/A"),
            parsed.get("debt_equity", "N/A"),
            parsed.get("revenue_growth_yoy", "N/A"),
            parsed.get("promoter_holding_pct", "N/A"),
        )
    else:
        logger.info("[fundamentals_fetch][%s] No fundamental ratios returned by yfinance", sym)
    return parsed
