"""
Purpose: Modules I & J — Portfolio performance vs Nifty 50 and evaluation clock projections.
Reads: closed_positions, open_positions, nav_history, trades, capital_inr.
Writes: none (pure deterministic transform).
Docs: docs/13-weekly-review.md, docs/12-evaluation.md
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

TARGET_CLOSED_TRADES = 50
TARGET_TRADING_DAYS = 60


def analyze_performance(
    *,
    closed_positions: list[dict[str, Any]] | None = None,
    open_positions: list[dict[str, Any]] | None = None,
    nav_history: list[dict[str, Any]] | None = None,
    trades: list[dict[str, Any]] | None = None,
    week_start: str = "",
    week_end: str = "",
    capital_inr: float = 1_000_000.0,
) -> dict[str, Any]:
    """Module I: closed-trade stats, NAV vs Nifty (week & inception), drawdown, cash utilization, costs."""
    closed = list(closed_positions or [])
    opens = list(open_positions or [])
    navs = sorted(nav_history or [], key=lambda r: str(r.get("date", ""))[:10])
    trade_rows = list(trades or [])

    n = len(closed)
    wins = [p for p in closed if float(p.get("realised_pnl_inr") or 0.0) > 0]
    losses = [p for p in closed if float(p.get("realised_pnl_inr") or 0.0) <= 0]
    r_all = [float(p.get("r_multiple") or 0.0) for p in closed]
    r_wins = [float(p.get("r_multiple") or 0.0) for p in wins]
    r_losses = [float(p.get("r_multiple") or 0.0) for p in losses]
    exits_by_reason = dict(Counter(str(p.get("exit_reason") or "UNKNOWN") for p in closed))
    costs_paid = round(sum(float(t.get("cost_inr") or 0.0) for t in trade_rows), 2)

    # Since-start portfolio vs Nifty return
    nav_start = float(navs[0].get("nav_inr") or capital_inr) if navs else capital_inr
    nav_end = float(navs[-1].get("nav_inr") or capital_inr) if navs else capital_inr
    port_since_start = round(((nav_end - capital_inr) / capital_inr) * 100.0, 2) if capital_inr > 0 else 0.0
    max_dd = round(min((float(r.get("drawdown_pct") or 0.0) for r in navs), default=0.0), 2)

    nifty_since_start: float | None = None
    nifty_pts = [float(r["nifty50_close"]) for r in navs if r.get("nifty50_close") and float(r["nifty50_close"]) > 0]
    if len(nifty_pts) >= 2:
        nifty_since_start = round(((nifty_pts[-1] - nifty_pts[0]) / nifty_pts[0]) * 100.0, 2)

    # Weekly NAV vs Nifty return
    week_navs = [
        r for r in navs
        if (not week_start or str(r.get("date", ""))[:10] >= week_start)
        and (not week_end or str(r.get("date", ""))[:10] <= week_end)
    ]
    prior_navs = [r for r in navs if week_start and str(r.get("date", ""))[:10] < week_start]
    base_nav_row = prior_navs[-1] if prior_navs else (week_navs[0] if week_navs else None)
    end_nav_row = week_navs[-1] if week_navs else (navs[-1] if navs else None)

    week_port_ret = 0.0
    week_nifty_ret: float | None = None
    if base_nav_row and end_nav_row:
        b_nav = float(base_nav_row.get("nav_inr") or capital_inr)
        e_nav = float(end_nav_row.get("nav_inr") or capital_inr)
        if b_nav > 0:
            week_port_ret = round(((e_nav - b_nav) / b_nav) * 100.0, 2)
        b_n = float(base_nav_row.get("nifty50_close") or 0.0)
        e_n = float(end_nav_row.get("nifty50_close") or 0.0)
        if b_n > 0 and e_n > 0:
            week_nifty_ret = round(((e_n - b_n) / b_n) * 100.0, 2)

    # Cash utilization: average % of NAV held idle in cash
    idle_pcts = []
    for r in (week_navs or navs):
        nv = float(r.get("nav_inr") or 0.0)
        cs = float(r.get("cash_inr") or 0.0)
        if nv > 0:
            idle_pcts.append((cs / nv) * 100.0)
    avg_cash_idle_pct = round(sum(idle_pcts) / len(idle_pcts), 1) if idle_pcts else 100.0

    zero_trades = (n == 0 and len(opens) == 0 and len(trade_rows) == 0)
    if zero_trades:
        if week_nifty_ret is not None:
            summary_note = (
                f"Zero trades taken; NAV equals starting capital (₹{capital_inr:,.0f}) "
                f"while Nifty 50 moved {week_nifty_ret:+.2f}% this week."
            )
        else:
            summary_note = f"Zero trades taken; NAV equals starting capital (₹{capital_inr:,.0f}). Nifty 50 benchmark not recorded yet."
    else:
        summary_note = (
            f"Portfolio {week_port_ret:+.2f}% this week ({port_since_start:+.2f}% since start) | "
            f"avg cash idle {avg_cash_idle_pct:.1f}%."
        )

    return {
        "capital_inr": round(capital_inr, 2),
        "nav_start_inr": round(nav_start, 2),
        "nav_inr": round(nav_end, 2),
        "closed_trades": n,
        "wins": len(wins),
        "hit_rate_pct": round((len(wins) / n) * 100.0, 1) if n > 0 else 0.0,
        "avg_r": round(sum(r_all) / n, 2) if n > 0 else 0.0,
        "avg_win_r": round(sum(r_wins) / len(r_wins), 2) if r_wins else 0.0,
        "avg_loss_r": round(sum(r_losses) / len(r_losses), 2) if r_losses else 0.0,
        "week_return_pct": week_port_ret,
        "since_start_return_pct": port_since_start,
        "nifty_week_return_pct": week_nifty_ret,
        "nifty_since_start_return_pct": nifty_since_start,
        "max_drawdown_pct": max_dd,
        "avg_cash_idle_pct": avg_cash_idle_pct,
        "open_positions_count": len(opens),
        "open_positions": [
            {
                "ticker": p.get("ticker", ""),
                "days_held": int(p.get("days_held") or 0),
                "unrealized_pnl_pct": round(float(p.get("unrealized_pnl_pct") or 0.0), 2),
            }
            for p in opens
        ],
        "exits_by_reason": exits_by_reason,
        "costs_paid_inr": costs_paid,
        "zero_trades": zero_trades,
        "summary_note": summary_note,
    }


def analyze_evaluation_clock(
    *,
    closed_positions: list[dict[str, Any]] | None = None,
    nav_history: list[dict[str, Any]] | None = None,
    as_of_date: str,
    target_trades: int = TARGET_CLOSED_TRADES,
    target_days: int = TARGET_TRADING_DAYS,
) -> dict[str, Any]:
    """Module J: progress toward 50 closed trades & 60 trading days, pace, projected completion."""
    closed = list(closed_positions or [])
    navs = list(nav_history or [])
    n_closed = len(closed)
    trading_days = len({str(r.get("date", ""))[:10] for r in navs if r.get("date")})

    try:
        ref_dt = date.fromisoformat(as_of_date[:10])
    except ValueError:
        ref_dt = date.today()
    cutoff_4w = (ref_dt - timedelta(days=28)).isoformat()
    closed_last_4w = sum(
        1 for p in closed
        if str(p.get("exit_date") or "")[:10] >= cutoff_4w
        and str(p.get("exit_date") or "")[:10] <= ref_dt.isoformat()
    )
    trades_per_week = round(closed_last_4w / 4.0, 2)

    remaining = max(0, target_trades - n_closed)
    if remaining == 0:
        projected_weeks: float | None = 0.0
        projected_date: str | None = ref_dt.isoformat()
        projection_label = "target reached"
    elif trades_per_week > 0:
        projected_weeks = round(remaining / trades_per_week, 1)
        projected_date = (ref_dt + timedelta(weeks=projected_weeks)).isoformat()
        projection_label = f"{projected_date} (~{projected_weeks:.1f} weeks)"
    else:
        projected_weeks = None
        projected_date = None
        projection_label = "not estimable"

    return {
        "closed_trades": n_closed,
        "target_trades": target_trades,
        "trades_progress_pct": round(min(100.0, (n_closed / target_trades) * 100.0), 1),
        "trading_days_elapsed": trading_days,
        "target_days": target_days,
        "days_progress_pct": round(min(100.0, (trading_days / target_days) * 100.0), 1),
        "closed_last_4_weeks": closed_last_4w,
        "trades_per_week": trades_per_week,
        "projected_weeks_to_50": projected_weeks,
        "projected_date": projected_date,
        "projection_label": projection_label,
    }
