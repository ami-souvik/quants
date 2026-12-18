"""
Purpose: Module H — Market regime context from Nifty 50 and universe bhavcopy_bars.
Reads: nav_history (Nifty closes) and bhavcopy_bars trailing window (optional).
Writes: none (pure deterministic transform). Context only — never alters trading behaviour.
Docs: docs/13-weekly-review.md
"""
from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any


def analyze_regime(
    *,
    nav_history: list[dict[str, Any]] | None = None,
    universe_bars: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Compute market breadth and Nifty trend context to explain signal scarcity:
      - Nifty vs 20D and 50D SMA
      - % of universe above 50D SMA
      - % of universe at 20D high
      - Median volume ratio (latest vs prior 20 sessions)
    """
    nifty_closes = [
        float(r["nifty50_close"])
        for r in (nav_history or [])
        if r.get("nifty50_close") is not None and float(r.get("nifty50_close") or 0.0) > 0
    ]

    nifty_last = nifty_closes[-1] if nifty_closes else None
    sma20 = (sum(nifty_closes[-20:]) / 20.0) if len(nifty_closes) >= 20 else None
    sma50 = (sum(nifty_closes[-50:]) / 50.0) if len(nifty_closes) >= 50 else None
    vs_sma20_pct = round(((nifty_last - sma20) / sma20) * 100.0, 2) if (nifty_last and sma20) else None
    vs_sma50_pct = round(((nifty_last - sma50) / sma50) * 100.0, 2) if (nifty_last and sma50) else None

    by_sym: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in universe_bars or []:
        sym = str(b.get("symbol", "")).upper()
        if sym:
            by_sym[sym].append(b)

    above_50d = 0
    checked_50d = 0
    at_20d_high = 0
    checked_20d = 0
    vol_ratios: list[float] = []

    for sym, rows in by_sym.items():
        srows = sorted(rows, key=lambda r: str(r.get("trade_date") or r.get("date", ""))[:10])
        closes = [float(r["close"]) for r in srows if r.get("close") is not None]
        highs = [float(r["high"]) for r in srows if r.get("high") is not None]
        vols = [float(r.get("volume") or 0.0) for r in srows]
        if not closes:
            continue
        last_c = closes[-1]

        if len(closes) >= 50:
            checked_50d += 1
            if last_c > (sum(closes[-50:]) / 50.0):
                above_50d += 1
        if len(highs) >= 20:
            checked_20d += 1
            prior_high = max(highs[-20:-1]) if len(highs) >= 20 else highs[-1]
            if last_c >= prior_high:
                at_20d_high += 1
        if len(vols) >= 21:
            prior_v = [v for v in vols[-21:-1] if v > 0]
            if prior_v:
                med_v = median(prior_v)
                if med_v > 0:
                    vol_ratios.append(vols[-1] / med_v)

    pct_above_50d = round((above_50d / checked_50d) * 100.0, 1) if checked_50d > 0 else None
    pct_at_20d_high = round((at_20d_high / checked_20d) * 100.0, 1) if checked_20d > 0 else None
    med_vol_ratio = round(median(vol_ratios), 2) if vol_ratios else None

    label = "INSUFFICIENT_DATA"
    if pct_above_50d is not None and pct_at_20d_high is not None:
        if pct_above_50d < 35.0 and pct_at_20d_high < 3.0:
            label = "LOW_BREADTH_RISK_OFF"
        elif pct_above_50d > 65.0 and pct_at_20d_high >= 5.0:
            label = "STRONG_RISK_ON"
        else:
            label = "MIXED_RANGEBOUND"

    return {
        "label": label,
        "nifty_close": round(nifty_last, 2) if nifty_last is not None else None,
        "nifty_sma20": round(sma20, 2) if sma20 is not None else None,
        "nifty_sma50": round(sma50, 2) if sma50 is not None else None,
        "nifty_vs_sma20_pct": vs_sma20_pct,
        "nifty_vs_sma50_pct": vs_sma50_pct,
        "universe_symbols_checked_50d": checked_50d,
        "pct_above_50d_sma": pct_above_50d,
        "pct_at_20d_high": pct_at_20d_high,
        "median_volume_ratio": med_vol_ratio,
        "note": "Context only — never changes trading behaviour.",
    }
