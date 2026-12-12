"""
Dynamic candidate scanner (WS4).

Builds up to 8 daily candidates from:
  - Volume and price breakouts across the liquid NSE universe
  - Results and order-win news from RSS feeds
  - FII/DII flow context
Falls back to the 15-stock seed only when the scan returns nothing.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from trader.config.tickers import SYMBOLS as FALLBACK_SEED_SYMBOLS
from trader.discovery.universe import get_liquid_universe, get_ticker_meta

logger = logging.getLogger(__name__)

_MAX_CANDIDATES = 8


@dataclass
class Candidate:
    symbol: str
    name: str
    sector: str
    trigger: str
    watch_out: str
    already_ran: bool = False
    return_20d_pct: float = 0.0
    avg_traded_value_cr: float = 0.0
    source_links: list[str] = field(default_factory=list)
    priority_score: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "sector": self.sector,
            "trigger": self.trigger,
            "watch_out": self.watch_out,
            "already_ran": self.already_ran,
            "return_20d_pct": round(self.return_20d_pct, 2),
            "avg_traded_value_cr": round(self.avg_traded_value_cr, 2),
            "source_links": self.source_links,
        }


def scan_candidates(
    market_bars: dict[str, list[dict[str, Any]]] | None = None,
    news_items: list[dict[str, Any]] | None = None,
    fii_dii_net_cr: float = 0.0,
    max_candidates: int = _MAX_CANDIDATES,
) -> list[Candidate]:
    """
    Scan the liquid universe for up to `max_candidates` (default 8) stocks.

    Args:
        market_bars: {symbol: list of chronological OHLCV dicts (open, high, low, close, volume)}
        news_items:  list of dicts with {symbol, title, url, category}
        fii_dii_net_cr: net institutional flow in INR Cr
    """
    candidates_by_sym: dict[str, Candidate] = {}
    bars_map = market_bars or {}
    news_list = news_items or []

    # 1. News catalysts (results beats, order wins)
    catalyst_keywords = ("order win", "results", "profit", "contract", "upgrade", "breakout", "guidance")
    for item in news_list:
        sym = str(item.get("symbol", "")).strip().upper()
        if not sym:
            continue
        title = str(item.get("title", ""))
        url = str(item.get("url", ""))
        lower = title.lower()
        if any(kw in lower for kw in catalyst_keywords):
            meta = get_ticker_meta(sym)
            existing = candidates_by_sym.get(sym)
            if existing:
                if url and url not in existing.source_links:
                    existing.source_links.append(url)
                existing.priority_score += 1.5
            else:
                candidates_by_sym[sym] = Candidate(
                    symbol=sym,
                    name=meta.name,
                    sector=meta.sector,
                    trigger=f"News catalyst: {title[:100]}",
                    watch_out="Verify follow-through volume; headline reactions can fade.",
                    source_links=[url] if url else [],
                    priority_score=2.0,
                )

    # 2. Volume & price breakouts
    for sym, bars in bars_map.items():
        if len(bars) < 21:
            continue
        latest = bars[-1]
        prev_20 = bars[-21:-1]
        close = float(latest["close"])
        vol = float(latest.get("volume", 0))
        avg_vol_20 = sum(float(b.get("volume", 0)) for b in prev_20) / len(prev_20)
        avg_tv_cr = (avg_vol_20 * close) / 1e7

        high_20 = max(float(b["high"]) for b in prev_20)
        close_20d_ago = float(prev_20[0]["close"])
        ret_20d = ((close - close_20d_ago) / close_20d_ago * 100) if close_20d_ago > 0 else 0.0
        already_ran = ret_20d > 20.0

        vol_ratio = (vol / avg_vol_20) if avg_vol_20 > 0 else 0.0
        is_breakout = close > high_20 and vol_ratio >= 1.5
        is_vol_spike = vol_ratio >= 2.0 and close >= float(latest["open"])

        if is_breakout or is_vol_spike:
            meta = get_ticker_meta(sym)
            trigger = (
                f"20D price breakout on {vol_ratio:.1f}x avg volume"
                if is_breakout
                else f"Volume surge ({vol_ratio:.1f}x 20D avg) with positive close"
            )
            if fii_dii_net_cr > 500:
                trigger += " · FII/DII net buying tailwind"
            watch_out = (
                f"Extended: up {ret_20d:.1f}% in 20D (chase risk)"
                if already_ran
                else "Check for upcoming results or resistance overhead."
            )
            score = (2.5 if is_breakout else 1.5) + min(vol_ratio, 4.0) * 0.3

            if sym in candidates_by_sym:
                cand = candidates_by_sym[sym]
                cand.trigger = f"{cand.trigger}; {trigger}"
                cand.already_ran = already_ran
                cand.return_20d_pct = ret_20d
                cand.avg_traded_value_cr = avg_tv_cr
                cand.priority_score += score
            else:
                candidates_by_sym[sym] = Candidate(
                    symbol=sym,
                    name=meta.name,
                    sector=meta.sector,
                    trigger=trigger,
                    watch_out=watch_out,
                    already_ran=already_ran,
                    return_20d_pct=ret_20d,
                    avg_traded_value_cr=avg_tv_cr,
                    priority_score=score,
                )

    ranked = sorted(candidates_by_sym.values(), key=lambda c: c.priority_score, reverse=True)
    if ranked:
        return ranked[:max_candidates]

    # Fallback seed: only when scan returns nothing
    logger.warning("[discovery] Scan returned 0 candidates — using fallback seed universe")
    fallback: list[Candidate] = []
    for sym in FALLBACK_SEED_SYMBOLS[:max_candidates]:
        meta = get_ticker_meta(sym)
        fallback.append(
            Candidate(
                symbol=sym,
                name=meta.name,
                sector=meta.sector,
                trigger="Fallback seed (quiet scan day)",
                watch_out="No fresh breakout/catalyst detected; verify setup before entry.",
            )
        )
    return fallback
