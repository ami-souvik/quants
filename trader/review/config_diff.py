"""
Purpose: Module K — Effective configuration snapshot and week-over-week config diff.
Reads: EffectiveRules, Settings, optional git commit SHA and previous week's config_snapshot.
Writes: none (pure deterministic transform). Never includes secrets or API keys.
Docs: docs/13-weekly-review.md, docs/12-evaluation.md
"""
from __future__ import annotations

import os
import subprocess
from typing import Any

from trader.config.rules import EffectiveRules
from trader.config.settings import Settings

CANONICAL_SCHEDULE = {
    "pre_market_ist": "08:23 Mon–Fri",
    "post_close_ist": "18:15 Mon–Fri",
    "watchdog_ist": "19:37 Mon–Fri",
    "weekly_review_ist": "10:13 Sat",
}


def resolve_git_sha() -> str:
    env_sha = os.environ.get("GITHUB_SHA", "").strip()
    if env_sha:
        return env_sha[:12]
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2.0,
        )
        return out.strip()
    except Exception:
        return ""


def build_config_snapshot(
    rules: EffectiveRules,
    settings: Settings,
    *,
    overrides: dict[str, str] | None = None,
    git_sha: str | None = None,
) -> dict[str, Any]:
    """Capture the non-secret effective configuration used during this review week."""
    return {
        "instance_id": rules.instance_id,
        "git_sha": git_sha if git_sha is not None else resolve_git_sha(),
        "horizon": rules.horizon,
        "max_horizon_days": rules.max_horizon_days,
        "max_stop_pct": rules.max_stop_pct,
        "risk_pct": rules.risk_pct,
        "max_open_positions": rules.max_open_positions,
        "capital_inr": rules.capital_inr,
        "autopilot_enabled": rules.autopilot_enabled,
        "paper_trading_mode": rules.paper_trading_mode,
        "autopilot_max_position_pct": rules.autopilot_max_position_pct,
        "max_position_pct": rules.max_position_pct,
        "circuit_breaker_drawdown": rules.circuit_breaker_drawdown,
        "weekly_loss_brake": rules.weekly_loss_brake,
        "min_rr": rules.min_rr,
        "min_score": rules.min_score,
        "event_window_days": rules.event_window_days,
        "event_unknown_policy": rules.event_unknown_policy,
        "min_avg_traded_value_cr": rules.min_avg_traded_value_cr,
        "stop_method": rules.stop_method,
        "round_trip_cost_bps": rules.round_trip_cost_bps,
        "daily_llm_budget_usd": rules.daily_llm_budget_usd,
        "max_research_candidates": settings.max_research_candidates,
        "overrides": dict(sorted((overrides or {}).items())),
        "models": {
            "news_sentiment": settings.agent_model_news_sentiment,
            "technical": settings.agent_model_technical,
            "fundamentals": settings.agent_model_fundamentals,
            "bull_bear": settings.agent_model_bull_bear,
            "portfolio_manager": settings.agent_model_portfolio_manager,
            "portfolio_manager_escalation": settings.agent_model_portfolio_manager_escalation,
        },
        "schedule": dict(CANONICAL_SCHEDULE),
    }


def _flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flat.update(_flatten(v, key))
        else:
            flat[key] = v
    return flat


def diff_configs(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare current config_snapshot against previous week's snapshot."""
    if not previous:
        return {
            "has_previous": False,
            "changed": False,
            "changes": [],
            "note": "No previous weekly report snapshot to compare against.",
        }
    cur_f = _flatten(current)
    prev_f = _flatten(previous)
    changes: list[dict[str, Any]] = []
    for k in sorted(set(cur_f.keys()) | set(prev_f.keys())):
        # Do not treat pure code commit bumps separately? Keep visible but mark clearly.
        old_v = prev_f.get(k)
        new_v = cur_f.get(k)
        if old_v != new_v:
            changes.append({"key": k, "previous": old_v, "current": new_v})
    return {
        "has_previous": True,
        "changed": len(changes) > 0,
        "change_count": len(changes),
        "changes": changes,
        "warning": "Config changed during evaluation window — review clock integrity." if changes else None,
    }
