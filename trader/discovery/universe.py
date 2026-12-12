"""
NSE universe metadata lookup (WS4).

Replaces the fixed 15-stock UNIVERSE dependency with a CSV-backed NSE liquid
universe (nse500.csv) plus graceful fallback for any NSE symbol.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from trader.config.tickers import UNIVERSE

_CSV_PATH = Path(__file__).resolve().parent.parent / "config" / "nse500.csv"


@dataclass(frozen=True)
class TickerMeta:
    symbol: str
    name: str
    sector: str


@lru_cache(maxsize=1)
def _load_universe_map() -> dict[str, TickerMeta]:
    mapping: dict[str, TickerMeta] = {}
    for t in UNIVERSE:
        mapping[t.symbol] = TickerMeta(symbol=t.symbol, name=t.name, sector=t.sector)

    if _CSV_PATH.exists():
        with open(_CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                sym = (row.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                name = (row.get("name") or sym).strip()
                sector = (row.get("sector") or "Unknown").strip()
                mapping[sym] = TickerMeta(symbol=sym, name=name, sector=sector)
    return mapping


def get_ticker_meta(symbol: str) -> TickerMeta:
    """Return TickerMeta (symbol, name, sector) for any NSE symbol."""
    sym = symbol.strip().upper().removesuffix(".NS").removesuffix(".BO")
    mapping = _load_universe_map()
    if sym in mapping:
        return mapping[sym]
    return TickerMeta(symbol=sym, name=sym, sector="Unknown")


def get_liquid_universe() -> list[TickerMeta]:
    """Return all symbols in the liquid NSE universe CSV."""
    return list(_load_universe_map().values())
