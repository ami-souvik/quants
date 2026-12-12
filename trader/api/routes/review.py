"""GET /api/review/summary, /lessons, /proposals, and POST /proposals/{id}/decision."""
from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException

from trader.api.schemas import (
    LessonResponse,
    ProposalDecisionRequest,
    ReviewSummaryResponse,
    RuleProposalResponse,
)
from trader.storage import postgres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/review", tags=["review"])


@router.get("/summary", response_model=ReviewSummaryResponse)
def get_review_summary() -> ReviewSummaryResponse:
    try:
        closed = postgres.get_closed_positions()
        lessons_rows = postgres.get_lessons(limit=10)
        proposals_rows = postgres.get_rule_proposals()
        nav_hist = postgres.get_nav_history()
    except Exception as exc:
        logger.warning("Failed to fetch review summary: %s", exc)
        closed, lessons_rows, proposals_rows, nav_hist = [], [], [], []

    n = len(closed)
    wins = sum(1 for c in closed if float(c.get("realised_pnl_inr") or 0.0) > 0)
    hit_rate = round((wins / n) * 100, 1) if n > 0 else 0.0
    r_vals = [float(c.get("r_multiple") or 0.0) for c in closed]
    avg_r = round(sum(r_vals) / n, 2) if n > 0 else 0.0

    port_ret = float(nav_hist[-1].get("cumulative_return_pct", 0.0)) if nav_hist else 0.0
    nifty_ret = 0.0
    if len(nav_hist) >= 2:
        start_n = float(nav_hist[0].get("nifty50_close") or 0.0)
        end_n = float(nav_hist[-1].get("nifty50_close") or 0.0)
        if start_n > 0 and end_n > 0:
            nifty_ret = round(((end_n - start_n) / start_n) * 100, 2)

    return ReviewSummaryResponse(
        closed_trades=n,
        sample_target=50,
        hit_rate_pct=hit_rate,
        avg_r=avg_r,
        portfolio_return_pct=round(port_ret, 2),
        nifty_return_pct=nifty_ret,
        lessons=[
            LessonResponse(
                id=r.get("id"),
                week_start=str(r.get("week_start", "")),
                text=r.get("text", ""),
                supporting_stats=r.get("supporting_stats", {}) or {},
                created_at=str(r.get("created_at")) if r.get("created_at") else None,
            )
            for r in lessons_rows
        ],
        proposals=[
            RuleProposalResponse(
                id=int(r["id"]),
                key=r["key"],
                current_value=str(r["current_value"]),
                proposed_value=str(r["proposed_value"]),
                rationale=r["rationale"],
                status=r["status"],
                created_at=str(r.get("created_at")) if r.get("created_at") else None,
                decided_at=str(r.get("decided_at")) if r.get("decided_at") else None,
            )
            for r in proposals_rows
        ],
    )


@router.get("/lessons", response_model=list[LessonResponse])
def get_review_lessons() -> list[LessonResponse]:
    rows = postgres.get_lessons(limit=20)
    return [
        LessonResponse(
            id=r.get("id"),
            week_start=str(r.get("week_start", "")),
            text=r.get("text", ""),
            supporting_stats=r.get("supporting_stats", {}) or {},
            created_at=str(r.get("created_at")) if r.get("created_at") else None,
        )
        for r in rows
    ]


@router.get("/proposals", response_model=list[RuleProposalResponse])
def get_review_proposals() -> list[RuleProposalResponse]:
    rows = postgres.get_rule_proposals()
    return [
        RuleProposalResponse(
            id=int(r["id"]),
            key=r["key"],
            current_value=str(r["current_value"]),
            proposed_value=str(r["proposed_value"]),
            rationale=r["rationale"],
            status=r["status"],
            created_at=str(r.get("created_at")) if r.get("created_at") else None,
            decided_at=str(r.get("decided_at")) if r.get("decided_at") else None,
        )
        for r in rows
    ]


@router.post("/proposals/{proposal_id}/decision", response_model=RuleProposalResponse)
def decide_proposal(proposal_id: int, req: ProposalDecisionRequest) -> RuleProposalResponse:
    try:
        row = postgres.decide_rule_proposal(proposal_id, req.decision)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return RuleProposalResponse(
        id=int(row["id"]),
        key=row["key"],
        current_value=str(row["current_value"]),
        proposed_value=str(row["proposed_value"]),
        rationale=row["rationale"],
        status=row["status"],
        created_at=str(row.get("created_at")) if row.get("created_at") else None,
        decided_at=str(row.get("decided_at")) if row.get("decided_at") else None,
    )
