"""
Weekly review analyzer (WS8).

Computes deterministic statistics from closed trades and gate results,
derives up to 5 structured lessons, and proposes whitelisted rule changes
(never auto-applied).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from trader.config.rules import WHITELISTED_OVERRIDE_KEYS


@dataclass
class ReviewStats:
    closed_trades: int
    wins: int
    hit_rate_pct: float
    avg_r: float
    avg_win_r: float
    avg_loss_r: float
    stop_hit_count: int
    target_hit_count: int
    time_exit_count: int
    rule_block_counts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "closed_trades": self.closed_trades,
            "wins": self.wins,
            "hit_rate_pct": self.hit_rate_pct,
            "avg_r": self.avg_r,
            "avg_win_r": self.avg_win_r,
            "avg_loss_r": self.avg_loss_r,
            "stop_hit_count": self.stop_hit_count,
            "target_hit_count": self.target_hit_count,
            "time_exit_count": self.time_exit_count,
            "rule_block_counts": self.rule_block_counts,
        }


def compute_review_stats(
    closed_positions: list[dict[str, Any]],
    gate_results: list[dict[str, Any]] | None = None,
) -> ReviewStats:
    n = len(closed_positions)
    wins_list = [p for p in closed_positions if float(p.get("realised_pnl_inr") or 0.0) > 0]
    losses_list = [p for p in closed_positions if float(p.get("realised_pnl_inr") or 0.0) <= 0]

    r_all = [float(p.get("r_multiple") or 0.0) for p in closed_positions]
    r_wins = [float(p.get("r_multiple") or 0.0) for p in wins_list]
    r_losses = [float(p.get("r_multiple") or 0.0) for p in losses_list]

    stop_hits = sum(1 for p in closed_positions if p.get("exit_reason") == "STOP_HIT")
    target_hits = sum(1 for p in closed_positions if p.get("exit_reason") == "TARGET_HIT")
    time_exits = sum(1 for p in closed_positions if p.get("exit_reason") == "TIME_EXIT")

    block_counts: dict[str, int] = {}
    for g in gate_results or []:
        for rule_id in g.get("failing_rules", []) or []:
            block_counts[rule_id] = block_counts.get(rule_id, 0) + 1

    return ReviewStats(
        closed_trades=n,
        wins=len(wins_list),
        hit_rate_pct=round((len(wins_list) / n) * 100, 1) if n > 0 else 0.0,
        avg_r=round(sum(r_all) / n, 2) if n > 0 else 0.0,
        avg_win_r=round(sum(r_wins) / len(r_wins), 2) if r_wins else 0.0,
        avg_loss_r=round(sum(r_losses) / len(r_losses), 2) if r_losses else 0.0,
        stop_hit_count=stop_hits,
        target_hit_count=target_hits,
        time_exit_count=time_exits,
        rule_block_counts=block_counts,
    )


def generate_structured_lessons(stats: ReviewStats) -> list[str]:
    """Produce up to 5 deterministic, data-grounded advisory lessons."""
    if stats.closed_trades == 0:
        return ["No closed trades yet — keep collecting data before drawing conclusions."]

    lessons: list[str] = []
    if stats.closed_trades < 50:
        lessons.append(
            f"Sample size is {stats.closed_trades}/50 closed trades; treat win rate ({stats.hit_rate_pct:.1f}%) and avg R ({stats.avg_r:+.2f}R) as noisy."
        )
    else:
        lessons.append(
            f"Across {stats.closed_trades} closed trades: hit rate {stats.hit_rate_pct:.1f}%, avg R {stats.avg_r:+.2f}R (wins {stats.avg_win_r:+.2f}R vs losses {stats.avg_loss_r:+.2f}R)."
        )

    if stats.stop_hit_count > stats.target_hit_count and stats.closed_trades >= 5:
        lessons.append(
            f"Stops triggered {stats.stop_hit_count} times vs {stats.target_hit_count} targets; review entry timing and ATR stop buffer."
        )
    if stats.time_exit_count > (stats.closed_trades * 0.4) and stats.closed_trades >= 5:
        lessons.append(
            f"{stats.time_exit_count}/{stats.closed_trades} trades closed on horizon time exit; catalysts may need longer holding windows."
        )
    if stats.rule_block_counts:
        top_rule = max(stats.rule_block_counts.items(), key=lambda kv: kv[1])
        lessons.append(f"Most frequent gate blocker: {top_rule[0]} ({top_rule[1]} candidates skipped).")

    return lessons[:5]


def generate_rule_proposals(
    stats: ReviewStats,
    current_min_rr: float = 2.0,
    current_min_score: float = 3.5,
) -> list[dict[str, str]]:
    """
    Propose whitelisted rule adjustments when sample size >= 20 and stats warrant it.
    Proposals are NEVER auto-applied.
    """
    if stats.closed_trades < 20:
        return []

    proposals: list[dict[str, str]] = []
    if stats.avg_r < 0.0 and current_min_score < 3.8:
        proposals.append({
            "key": "MIN_SCORE",
            "current_value": str(current_min_score),
            "proposed_value": str(round(current_min_score + 0.25, 2)),
            "rationale": f"Average R is {stats.avg_r:+.2f}R over {stats.closed_trades} trades; raising MIN_SCORE filters marginal setups.",
        })
    if stats.hit_rate_pct < 40.0 and current_min_rr < 2.5:
        proposals.append({
            "key": "MIN_RR",
            "current_value": str(current_min_rr),
            "proposed_value": str(round(current_min_rr + 0.25, 2)),
            "rationale": f"Hit rate is {stats.hit_rate_pct:.1f}%; requiring higher net R:R improves expectancy.",
        })
    return [p for p in proposals if p["key"] in WHITELISTED_OVERRIDE_KEYS]
