"""
Dynamic candidate scanner (WS4).

Builds up to 8 daily candidates in pandas from:
  - Volume spikes (today's volume vs median of prior 20 non-zero-volume sessions)
    and 20D price breakouts across the full NIFTY 500 equity universe
  - Delivery percentage (`deliv_pct` from NSE Bhavcopy when available)
  - Results and order-win news from RSS feeds
  - FII/DII flow context
Falls back to the seed list only when the scan returns nothing.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from trader.config.tickers import SYMBOLS as FALLBACK_SEED_SYMBOLS
from trader.discovery.universe import get_ticker_meta

logger = logging.getLogger(__name__)

_MAX_CANDIDATES = 8
_MIN_BARS_REQUIRED = 19
BREAKOUT_LOOKBACK = 20
ALREADY_RAN_RET_20D_PCT = 20.0
BREAKOUT_DEFAULT_VOL_RATIO = 1.5


def is_already_ran(ret_20d_pct: float) -> bool:
    """Shared `already_ran` definition reused by legacy scanner and deterministic screen."""
    return float(ret_20d_pct) > ALREADY_RAN_RET_20D_PCT


def is_breakout_trigger(close: float, high_20: float) -> bool:
    """Shared 20-day breakout price trigger reused by legacy scanner and deterministic screen."""
    return float(close) > float(high_20)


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
    deliv_pct: float | None = None
    series: str = "EQ"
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
            "deliv_pct": round(self.deliv_pct, 2) if self.deliv_pct is not None else None,
            "series": self.series,
            "source_links": self.source_links,
        }


def score_universe_bars(
    market_bars: dict[str, list[dict[str, Any]]],
    *,
    fii_dii_net_cr: float = 0.0,
    min_bars: int = _MIN_BARS_REQUIRED,
) -> pd.DataFrame:
    """
    Evaluate all universe symbols in pandas and return a ranked DataFrame of
    breakout / volume-surge signals using median non-zero prior volume.
    Symbols with fewer than `min_bars` sessions (e.g. renames/new listings) are skipped.
    """
    records: list[dict[str, Any]] = []
    skipped_short: list[str] = []

    for sym, bars in market_bars.items():
        if len(bars) < min_bars:
            skipped_short.append(f"{sym}({len(bars)})")
            continue

        df = pd.DataFrame(bars).tail(21).reset_index(drop=True)
        if len(df) < 2:
            continue

        latest = df.iloc[-1]
        prev = df.iloc[:-1]

        close = float(latest["close"])
        open_p = float(latest["open"])
        vol = float(latest.get("volume", 0) or 0)

        prev_vols = pd.to_numeric(prev["volume"], errors="coerce").fillna(0.0)
        nonzero_vols = prev_vols[prev_vols > 0]
        median_vol_20 = float(nonzero_vols.median()) if len(nonzero_vols) > 0 else 0.0
        avg_vol_20 = float(prev_vols.mean()) if len(prev_vols) > 0 else 0.0
        avg_tv_cr = (avg_vol_20 * close) / 1e7

        high_20 = float(pd.to_numeric(prev["high"], errors="coerce").max())
        close_start = float(prev.iloc[0]["close"])
        ret_20d = ((close - close_start) / close_start * 100.0) if close_start > 0 else 0.0
        already_ran = is_already_ran(ret_20d)

        vol_ratio = (vol / median_vol_20) if median_vol_20 > 0 else 0.0
        is_breakout = is_breakout_trigger(close, high_20) and vol_ratio >= BREAKOUT_DEFAULT_VOL_RATIO
        is_vol_spike = vol_ratio >= 2.0 and close >= open_p

        if not (is_breakout or is_vol_spike):
            continue

        deliv_raw = latest.get("deliv_pct")
        deliv_pct = float(deliv_raw) if deliv_raw is not None and pd.notna(deliv_raw) else None
        series = str(latest.get("series") or "EQ").upper()

        score = (2.5 if is_breakout else 1.5) + min(vol_ratio, 4.0) * 0.3
        if deliv_pct is not None:
            if deliv_pct >= 45.0:
                score += 0.3
            elif deliv_pct < 20.0:
                score -= 0.2

        trigger = (
            f"20D price breakout on {vol_ratio:.1f}x median volume"
            if is_breakout
            else f"Volume surge ({vol_ratio:.1f}x 20D median) with positive close"
        )
        if deliv_pct is not None:
            trigger += f" · {deliv_pct:.0f}% deliv"
        if fii_dii_net_cr > 500:
            trigger += " · FII/DII net buying tailwind"

        watch_out = (
            f"Extended: up {ret_20d:.1f}% in 20D (chase risk)"
            if already_ran
            else "Check for upcoming results or resistance overhead."
        )

        records.append({
            "symbol": sym.strip().upper(),
            "series": series,
            "trigger": trigger,
            "watch_out": watch_out,
            "already_ran": already_ran,
            "return_20d_pct": ret_20d,
            "avg_traded_value_cr": avg_tv_cr,
            "deliv_pct": deliv_pct,
            "vol_ratio": vol_ratio,
            "priority_score": score,
        })

    if skipped_short:
        logger.info(
            "[discovery] Skipped %d symbols with <%d bars (e.g. %s)",
            len(skipped_short), min_bars, ", ".join(skipped_short[:5]),
        )

    if not records:
        return pd.DataFrame()
    return pd.DataFrame(records).sort_values("priority_score", ascending=False).reset_index(drop=True)


def scan_candidates(
    market_bars: dict[str, list[dict[str, Any]]] | None = None,
    news_items: list[dict[str, Any]] | None = None,
    fii_dii_net_cr: float = 0.0,
    max_candidates: int = _MAX_CANDIDATES,
) -> list[Candidate]:
    """
    Scan the liquid universe for up to `max_candidates` (default 8) stocks.

    Args:
        market_bars: {symbol: list of chronological OHLCV dicts (open, high, low, close, volume[, deliv_pct, series])}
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
                    series=meta.series,
                    trigger=f"News catalyst: {title[:100]}",
                    watch_out="Verify follow-through volume; headline reactions can fade.",
                    source_links=[url] if url else [],
                    priority_score=2.0,
                )

    # 2. Pandas ranking over volume & price breakouts
    if bars_map:
        df_ranked = score_universe_bars(bars_map, fii_dii_net_cr=fii_dii_net_cr)
        for row in df_ranked.to_dict(orient="records"):
            sym = str(row["symbol"])
            meta = get_ticker_meta(sym)
            deliv = row.get("deliv_pct")
            deliv_val = float(deliv) if deliv is not None and pd.notna(deliv) else None
            series = str(row.get("series") or meta.series or "EQ").upper()
            if sym in candidates_by_sym:
                cand = candidates_by_sym[sym]
                cand.trigger = f"{cand.trigger}; {row['trigger']}"
                cand.already_ran = bool(row["already_ran"])
                cand.return_20d_pct = float(row["return_20d_pct"])
                cand.avg_traded_value_cr = float(row["avg_traded_value_cr"])
                cand.deliv_pct = deliv_val
                cand.series = series
                cand.priority_score += float(row["priority_score"])
            else:
                candidates_by_sym[sym] = Candidate(
                    symbol=sym,
                    name=meta.name,
                    sector=meta.sector,
                    series=series,
                    trigger=str(row["trigger"]),
                    watch_out=str(row["watch_out"]),
                    already_ran=bool(row["already_ran"]),
                    return_20d_pct=float(row["return_20d_pct"]),
                    avg_traded_value_cr=float(row["avg_traded_value_cr"]),
                    deliv_pct=deliv_val,
                    priority_score=float(row["priority_score"]),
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
                series=meta.series,
                trigger="Fallback seed (quiet scan day)",
                watch_out="No fresh breakout/catalyst detected; verify setup before entry.",
            )
        )
    return fallback
