"""
Weekly review entry point (10:00 IST Saturday).

Reads closed trades, computes deterministic stats, writes up to 5 lessons,
stores any whitelisted rule proposals (never auto-applied), and sends the
WEEKLY_REVIEW Slack alert.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from trader.alerts.slack import AlertEvent, send
from trader.config.rules import get_effective_rules
from trader.review.analyzer import (
    compute_review_stats,
    generate_rule_proposals,
    generate_structured_lessons,
)
from trader.storage import postgres

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def main() -> int:
    raw = os.environ.get("PAPER_TRADING_MODE", "true").lower()
    if raw not in ("1", "true", "yes"):
        logger.critical("PAPER_TRADING_MODE must be true. Aborting.")
        return 1

    today = datetime.now(IST).date()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    run_date = today.isoformat()

    try:
        closed = postgres.get_closed_positions()
        profile = postgres.get_profile()
        overrides = postgres.get_rule_overrides()
        rules = get_effective_rules(profile=profile, overrides=overrides)
    except Exception as exc:
        logger.warning("Weekly review DB read failed: %s", exc)
        send(AlertEvent(
            kind="RUN_FAILED",
            severity="URGENT",
            run_date=run_date,
            payload={"job": "weekly_review", "error": str(exc)},
        ))
        return 1

    stats = compute_review_stats(closed)
    lessons = generate_structured_lessons(stats)
    for text in lessons:
        postgres.insert_lesson(week_start=week_start, text=text, supporting_stats=stats.as_dict())

    proposals = generate_rule_proposals(
        stats,
        current_min_rr=rules.min_rr,
        current_min_score=rules.min_score,
    )
    for prop in proposals:
        postgres.insert_rule_proposal(
            key=prop["key"],
            current_value=prop["current_value"],
            proposed_value=prop["proposed_value"],
            rationale=prop["rationale"],
        )

    send(AlertEvent(
        kind="WEEKLY_REVIEW",
        severity="INFO",
        run_date=run_date,
        payload={
            "closed_trades": stats.closed_trades,
            "hit_rate_pct": stats.hit_rate_pct,
            "pending_proposals": len(proposals),
        },
    ))
    logger.info(
        "Weekly review complete: %d closed trades, %d lessons, %d proposals.",
        stats.closed_trades, len(lessons), len(proposals),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
