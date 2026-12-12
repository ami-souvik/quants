"""GET/PUT /api/profile and POST /api/autopilot."""
from __future__ import annotations

import logging
from fastapi import APIRouter

from trader.api.schemas import AutopilotToggleRequest, ProfilePayload, ProfileResponse
from trader.config.settings import get_settings
from trader.storage import postgres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["profile"])


@router.get("/profile", response_model=ProfileResponse)
def get_profile() -> ProfileResponse:
    settings = get_settings()
    try:
        row = postgres.get_profile()
    except Exception as exc:
        logger.warning("Failed to fetch profile: %s", exc)
        row = None

    if not row:
        return ProfileResponse(
            instance_id=settings.instance_id,
            exists=False,
            horizon="swing",
            risk_pct=0.01,
            max_positions=settings.max_open_positions,
            capital_inr=settings.initial_capital_inr,
            autopilot_enabled=settings.autopilot_enabled,
            slack_enabled=settings.slack_alerts_enabled,
        )

    return ProfileResponse(
        instance_id=row.get("instance_id", settings.instance_id),
        exists=True,
        horizon=row.get("horizon", "swing"),
        risk_pct=float(row.get("risk_pct", 0.01)),
        max_positions=int(row.get("max_positions", settings.max_open_positions)),
        capital_inr=float(row.get("capital_inr", settings.initial_capital_inr)),
        autopilot_enabled=bool(row.get("autopilot_enabled", True)),
        slack_enabled=bool(row.get("slack_enabled", False)),
        updated_at=str(row.get("updated_at")) if row.get("updated_at") else None,
    )


@router.put("/profile", response_model=ProfileResponse)
def put_profile(payload: ProfilePayload) -> ProfileResponse:
    row = postgres.upsert_profile(payload.model_dump())
    return ProfileResponse(
        instance_id=row.get("instance_id", get_settings().instance_id),
        exists=True,
        horizon=row.get("horizon", payload.horizon),
        risk_pct=float(row.get("risk_pct", payload.risk_pct)),
        max_positions=int(row.get("max_positions", payload.max_positions)),
        capital_inr=float(row.get("capital_inr", payload.capital_inr)),
        autopilot_enabled=bool(row.get("autopilot_enabled", payload.autopilot_enabled)),
        slack_enabled=bool(row.get("slack_enabled", payload.slack_enabled)),
        updated_at=str(row.get("updated_at")) if row.get("updated_at") else None,
    )


@router.post("/autopilot")
def toggle_autopilot(req: AutopilotToggleRequest) -> dict:
    row = postgres.set_autopilot_enabled(req.enabled)
    return {
        "instance_id": row.get("instance_id", get_settings().instance_id),
        "autopilot_enabled": bool(row.get("autopilot_enabled", req.enabled)),
    }
