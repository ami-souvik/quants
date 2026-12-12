"""
Single source of truth for investor profile and effective trading rules.

Merges environment Settings, the persisted InvestorProfile row, and any
approved whitelisted rule_overrides from the weekly review loop.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from trader.config.settings import Settings, get_settings

HorizonType = Literal["swing", "positional", "long_term"]

# Horizon -> (max_horizon_days, max_stop_pct)
HORIZON_LIMITS: dict[HorizonType, tuple[int, float]] = {
    "swing": (15, 0.08),
    "positional": (126, 0.15),
    "long_term": (365, 0.25),
}

WHITELISTED_OVERRIDE_KEYS: frozenset[str] = frozenset({
    "MIN_RR",
    "MIN_SCORE",
    "EVENT_WINDOW_DAYS",
    "STOP_METHOD",
})


class InvestorProfile(BaseModel):
    instance_id: str = "main"
    horizon: HorizonType = "swing"
    risk_pct: float = Field(default=0.01, ge=0.001, le=0.05)
    max_positions: int = Field(default=5, ge=1, le=20)
    capital_inr: float = Field(default=1_000_000.0, gt=0.0)
    autopilot_enabled: bool = True
    slack_enabled: bool = False


class EffectiveRules(BaseModel):
    instance_id: str
    horizon: HorizonType
    max_horizon_days: int
    max_stop_pct: float
    risk_pct: float
    max_open_positions: int
    capital_inr: float
    max_position_pct: float          # hard 15% NAV cap
    autopilot_max_position_pct: float  # autopilot 10% NAV cap
    circuit_breaker_drawdown: float  # hard 10% drawdown cap
    autopilot_enabled: bool
    slack_enabled: bool
    paper_trading_mode: bool
    min_rr: float
    min_score: float
    event_window_days: int
    event_unknown_policy: Literal["block", "allow"]
    weekly_loss_brake: float
    min_avg_traded_value_cr: float
    daily_llm_budget_usd: float
    stop_method: str
    round_trip_cost_bps: float = 28.0


def get_effective_rules(
    profile: InvestorProfile | dict[str, Any] | None = None,
    overrides: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> EffectiveRules:
    """
    Merge Settings + InvestorProfile + approved rule_overrides into EffectiveRules.

    Priority:
      1. Environment hard safety gates (PAPER_TRADING_MODE)
      2. Approved whitelisted overrides (MIN_RR, MIN_SCORE, EVENT_WINDOW_DAYS, STOP_METHOD)
      3. InvestorProfile (horizon, risk_pct, max_positions, capital_inr, autopilot_enabled, slack_enabled)
      4. Settings defaults
    """
    cfg = settings or get_settings()

    if profile is None:
        prof = InvestorProfile(
            instance_id=cfg.instance_id,
            max_positions=cfg.max_open_positions,
            capital_inr=cfg.initial_capital_inr,
            autopilot_enabled=cfg.autopilot_enabled,
            slack_enabled=cfg.slack_alerts_enabled,
        )
    elif isinstance(profile, dict):
        prof = InvestorProfile(
            instance_id=profile.get("instance_id", cfg.instance_id),
            horizon=profile.get("horizon", "swing"),
            risk_pct=float(profile.get("risk_pct", 0.01)),
            max_positions=int(profile.get("max_positions", cfg.max_open_positions)),
            capital_inr=float(profile.get("capital_inr", cfg.initial_capital_inr)),
            autopilot_enabled=bool(profile.get("autopilot_enabled", cfg.autopilot_enabled)),
            slack_enabled=bool(profile.get("slack_enabled", cfg.slack_alerts_enabled)),
        )
    else:
        prof = profile

    max_horizon_days, max_stop_pct = HORIZON_LIMITS.get(prof.horizon, (15, 0.08))

    min_rr = cfg.min_rr
    min_score = cfg.min_score
    event_window_days = cfg.event_window_days
    stop_method = cfg.stop_method

    if overrides:
        for k, v in overrides.items():
            if k not in WHITELISTED_OVERRIDE_KEYS:
                continue
            if k == "MIN_RR":
                min_rr = float(v)
            elif k == "MIN_SCORE":
                min_score = float(v)
            elif k == "EVENT_WINDOW_DAYS":
                event_window_days = int(v)
            elif k == "STOP_METHOD":
                stop_method = str(v)

    # Autopilot is active only if BOTH env setting and profile flag allow it
    autopilot_active = bool(cfg.autopilot_enabled and prof.autopilot_enabled and cfg.paper_trading_mode)

    return EffectiveRules(
        instance_id=prof.instance_id or cfg.instance_id,
        horizon=prof.horizon,
        max_horizon_days=max_horizon_days,
        max_stop_pct=max_stop_pct,
        risk_pct=prof.risk_pct,
        max_open_positions=prof.max_positions,
        capital_inr=prof.capital_inr,
        max_position_pct=cfg.max_position_pct,
        autopilot_max_position_pct=cfg.autopilot_max_position_pct,
        circuit_breaker_drawdown=cfg.circuit_breaker_drawdown,
        autopilot_enabled=autopilot_active,
        slack_enabled=bool(cfg.slack_alerts_enabled or prof.slack_enabled),
        paper_trading_mode=cfg.paper_trading_mode,
        min_rr=min_rr,
        min_score=min_score,
        event_window_days=event_window_days,
        event_unknown_policy=cfg.event_unknown_policy,
        weekly_loss_brake=cfg.weekly_loss_brake,
        min_avg_traded_value_cr=cfg.min_avg_traded_value_cr,
        daily_llm_budget_usd=cfg.daily_llm_budget_usd,
        stop_method=stop_method,
    )
