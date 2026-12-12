"""GET /api/alerts and POST /api/alerts/test."""
from __future__ import annotations

import logging
from fastapi import APIRouter, Query

from trader.api.schemas import AlertResponse, AlertsResponse
from trader.storage import postgres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["alerts"])


@router.get("/alerts", response_model=AlertsResponse)
def get_alerts(limit: int = Query(default=10, ge=1, le=100)) -> AlertsResponse:
    try:
        rows = postgres.get_recent_alerts(limit=limit)
    except Exception as exc:
        logger.warning("Failed to fetch alerts: %s", exc)
        rows = []

    alerts = [
        AlertResponse(
            id=r.get("id"),
            created_at=str(r.get("created_at")) if r.get("created_at") else None,
            kind=r.get("kind", ""),
            severity=r.get("severity", "INFO"),
            dedupe_key=r.get("dedupe_key", ""),
            payload=r.get("payload", {}) or {},
            delivered=bool(r.get("delivered", False)),
            error=r.get("error"),
        )
        for r in rows
    ]
    return AlertsResponse(alerts=alerts)


@router.post("/alerts/test")
def send_test_alert() -> dict:
    from trader.alerts.slack import send_test_message

    ok, err = send_test_message()
    return {"delivered": ok, "error": err}
