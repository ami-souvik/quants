"""
Single configuration object for the deterministic full-EQ screening pipeline.

All defaults are documented starting values — do NOT tune these against recent results.
"""
from __future__ import annotations

from dataclasses import dataclass

# Single corporate-action split/bonus threshold shared by bhavcopy.py and eod_store.py.
# Chosen as 0.03 (3%): catches all splits and bonuses >= 1:30 while avoiding false
# positives from minor dividends or exchange reference-price rounding.
CORPORATE_ACTION_THRESHOLD: float = 0.03


@dataclass(frozen=True)
class ScreenConfig:
    # Step 2: EOD store & corporate actions
    daily_gap_fill_sessions: int = 5
    corporate_action_diff_threshold: float = CORPORATE_ACTION_THRESHOLD  # >3% diff between stored close and prev_close
    corporate_action_cooldown_sessions: int = 5       # exclude symbol for 5 sessions after split/bonus
    eod_table_size_alert_mb: float = 300.0            # alert if eod_bars exceeds ~300 MB

    # Step 3: Eligible universe (all EQ)
    min_history_sessions: int = 120                   # minimum sessions of history up to trade date
    min_price: float = 50.0                           # minimum close price (INR)
    liquidity_lookback_sessions: int = 20             # window for average traded value (G3 threshold read from EffectiveRules)
    universe_median_lookback_sessions: int = 20       # lookback for eligible universe size median
    universe_size_floor_ratio: float = 0.70           # halt selection if eligible < 70% of 20D median

    # Step 4: Deterministic signals
    sma_fast_period: int = 20
    sma_slow_period: int = 50
    breakout_min_vol_ratio: float = 1.5               # volume / 20D median non-zero prior volume
    pullback_atr_period: int = 14
    pullback_atr_tolerance: float = 1.0               # price touched within 1 ATR14 of SMA20 or SMA50
    pullback_touch_lookback_sessions: int = 3         # touch window in sessions (including trade date)
    rs_lookback_sessions: int = 63                    # ~3-month relative strength vs Nifty
    pullback_min_rs_pct: float = 60.0                 # minimum rs_pct percentile for pullbacks

    # Step 5: Staged deterministic gates & ranking
    max_candidates: int = 8                           # max survivors sent to LLM research
    max_per_sector: int = 3                           # sector concentration cap before external gates
    levels_bar_window: int = 90                       # trailing bars passed to compute_levels_and_size

    # Composite ranking score weights (must sum to 1.0)
    weight_trend_strength: float = 0.25
    weight_rs_pct: float = 0.25
    weight_vol_ratio: float = 0.20
    weight_delivery_pct: float = 0.15
    weight_net_rr_headroom: float = 0.15

    # Neutral fallback score when delivery_pct is missing (e.g. UDiFF without MTO)
    neutral_delivery_pct: float = 40.0

    # Step 7: Replay simulation
    replay_max_hold_sessions: int = 15                # max hold window in trading sessions
