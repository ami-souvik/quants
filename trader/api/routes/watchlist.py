"""GET /api/watchlist and GET /api/stock/{symbol}."""
from __future__ import annotations

import logging
from fastapi import APIRouter, Query

from trader.api.schemas import StockDeepDiveResponse, WatchlistEntryResponse, WatchlistResponse
from trader.discovery.universe import get_ticker_meta
from trader.storage import postgres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["watchlist"])


@router.get("/watchlist", response_model=WatchlistResponse)
def get_watchlist(date: str | None = Query(default=None)) -> WatchlistResponse:
    try:
        rows = postgres.get_watchlist(date_str=date)
    except Exception as exc:
        logger.warning("Failed to fetch watchlist: %s", exc)
        rows = []

    entries = [
        WatchlistEntryResponse(
            date=str(r.get("date", date or "")),
            symbol=r.get("symbol", ""),
            name=r.get("name", ""),
            sector=r.get("sector", ""),
            trigger=r.get("trigger", ""),
            watch_out=r.get("watch_out", ""),
            already_ran=bool(r.get("already_ran", False)),
            score=float(r.get("score", 0.0)),
            label=r.get("label", "Avoid for now"),
            status=r.get("status", "SKIPPED"),
            skip_reasons=r.get("skip_reasons", []) or [],
            sources=r.get("sources", []) or [],
        )
        for r in rows
    ]
    resolved_date = entries[0].date if entries else date
    return WatchlistResponse(date=resolved_date, entries=entries)


@router.get("/stock/{symbol}", response_model=StockDeepDiveResponse)
def get_stock_deep_dive(symbol: str, date: str | None = Query(default=None)) -> StockDeepDiveResponse:
    sym = symbol.strip().upper()
    meta = get_ticker_meta(sym)
    try:
        research = postgres.get_research_report(sym, date_str=date)
        gate = postgres.get_gate_result(sym, date_str=date)
    except Exception as exc:
        logger.warning("Failed to fetch deep dive for %s: %s", sym, exc)
        research, gate = None, None

    resolved_date = (
        str(research.get("date")) if research and research.get("date")
        else (str(gate.get("date")) if gate and gate.get("date") else date)
    )
    return StockDeepDiveResponse(
        symbol=sym,
        name=meta.name,
        sector=meta.sector,
        date=resolved_date,
        research=research,
        gate=gate,
    )
