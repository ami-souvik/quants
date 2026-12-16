"""
NSE universe metadata lookup (WS4).

Supports both NSE's official NIFTY 500 CSV format (`Company Name,Industry,Symbol,Series,ISIN Code`)
and compact internal format (`symbol,name,sector[,series,isin]`), with graceful fallback
for any NSE symbol and ISIN lookup for symbol renames.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_CSV_PATH = Path(__file__).resolve().parent.parent / "config" / "nse500.csv"

_INDUSTRY_TO_SECTOR: dict[str, str] = {
    "Information Technology": "IT",
    "Automobile and Auto Components": "Auto",
    "Healthcare": "Pharma",
    "Fast Moving Consumer Goods": "FMCG",
    "Oil Gas & Consumable Fuels": "Energy",
    "Construction Materials": "Cement",
    "Telecommunication": "Telecom",
    "Media Entertainment & Publication": "Media",
}


def _normalize_sector(raw_sector: str) -> str:
    clean = raw_sector.strip()
    if not clean:
        return "Unknown"
    return _INDUSTRY_TO_SECTOR.get(clean, clean)


@dataclass(frozen=True)
class TickerMeta:
    symbol: str
    name: str
    sector: str
    series: str = "EQ"
    isin: str = ""


@lru_cache(maxsize=1)
def _load_universe_map() -> dict[str, TickerMeta]:
    mapping: dict[str, TickerMeta] = {}
    if _CSV_PATH.exists():
        with open(_CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                clean_row = {
                    (k.strip() if k else ""): (v.strip() if isinstance(v, str) else "")
                    for k, v in row.items()
                }
                sym = (clean_row.get("symbol") or clean_row.get("Symbol") or "").upper()
                if not sym:
                    continue
                name = clean_row.get("name") or clean_row.get("Company Name") or sym
                raw_sector = clean_row.get("sector") or clean_row.get("Industry") or "Unknown"
                series = (clean_row.get("series") or clean_row.get("Series") or "EQ").upper()
                isin = (clean_row.get("isin") or clean_row.get("ISIN Code") or "").upper()
                mapping[sym] = TickerMeta(
                    symbol=sym,
                    name=name,
                    sector=_normalize_sector(raw_sector),
                    series=series,
                    isin=isin,
                )
    return mapping


@lru_cache(maxsize=1)
def _load_isin_map() -> dict[str, TickerMeta]:
    return {m.isin: m for m in _load_universe_map().values() if m.isin}


def get_ticker_meta(symbol: str, *, isin: str = "") -> TickerMeta:
    """Return TickerMeta for any NSE symbol (with optional ISIN fallback on renames)."""
    sym = symbol.strip().upper().removesuffix(".NS").removesuffix(".BO")
    mapping = _load_universe_map()
    if sym in mapping:
        return mapping[sym]
    if isin:
        by_isin = _load_isin_map().get(isin.strip().upper())
        if by_isin is not None:
            return by_isin
    return TickerMeta(symbol=sym, name=sym, sector="Unknown")


def get_liquid_universe(*, include_non_equity: bool = False) -> list[TickerMeta]:
    """
    Return NIFTY 500 constituents from CSV.
    By default returns equity series ('EQ' and 'BE'), excluding REITs/InvITs ('RR') etc.
    """
    all_items = list(_load_universe_map().values())
    if include_non_equity:
        return all_items
    return [m for m in all_items if m.series in ("EQ", "BE", "")]


def get_equity_symbol_set() -> set[str]:
    """Set of tradable equity symbols (EQ + BE) in the CSV universe."""
    return {m.symbol for m in get_liquid_universe(include_non_equity=False)}
