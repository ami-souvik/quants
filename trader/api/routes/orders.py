"""GET /api/orders/pending."""
from __future__ import annotations

import logging
from fastapi import APIRouter

from trader.api.schemas import PendingOrderResponse, PendingOrdersResponse
from trader.storage import postgres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["orders"])


@router.get("/orders/pending", response_model=PendingOrdersResponse)
def get_pending_orders() -> PendingOrdersResponse:
    try:
        rows = postgres.get_pending_orders(status="QUEUED")
    except Exception as exc:
        logger.warning("Failed to fetch pending orders: %s", exc)
        rows = []

    orders = [
        PendingOrderResponse(
            id=r.get("id"),
            created_date=str(r.get("created_date", "")),
            symbol=r.get("symbol", ""),
            qty=int(r.get("qty", 0)),
            entry_low=float(r.get("entry_low", 0.0)),
            entry_high=float(r.get("entry_high", 0.0)),
            stop=float(r.get("stop", 0.0)),
            target1=float(r.get("target1", 0.0)),
            target2=float(r.get("target2", 0.0)),
            horizon_days=int(r.get("horizon_days", 5)),
            sector=r.get("sector", ""),
            thesis_summary=r.get("thesis_summary", ""),
            score=float(r.get("score", 0.0)),
            status=r.get("status", "QUEUED"),
            expiry_reason=r.get("expiry_reason"),
        )
        for r in rows
    ]
    return PendingOrdersResponse(orders=orders)
