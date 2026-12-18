"""
Purpose: Weekly review stats, deterministic lessons (deduplicated), and whitelisted rule proposals.
Reads: closed positions, gate results, optional findings, near-miss cohorts, and previous lessons.
Writes: none (pure deterministic transform). Proposals are NEVER auto-applied.
Docs: docs/13-weekly-review.md, docs/12-evaluation.md
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from trader.config.rules import WHITELISTED_OVERRIDE_KEYS

RESET_CLOCK_WARNING = "Applying this override resets the frozen-config evaluation clock."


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


def generate_structured_lessons(
    stats: ReviewStats,
    *,
    findings: list[dict[str, Any]] | None = None,
    prev_lessons: list[str] | None = None,
) -> list[str]:
    """
    Produce up to 5 deterministic, data-grounded advisory lessons.
    When `findings` are provided, derives lessons from top findings first and
    deduplicates against `prev_lessons`.
    """
    prev_set = {t.strip().lower() for t in (prev_lessons or []) if t}
    candidates: list[str] = []

    if findings:
        for f in findings:
            title = str(f.get("title", "")).strip()
            ev = str(f.get("evidence", "")).strip()
            if title:
                candidates.append(f"{title}: {ev}" if ev else title)

    if stats.closed_trades == 0:
        if not candidates:
            candidates.append("No closed trades yet — keep collecting data before drawing conclusions.")
            if stats.rule_block_counts:
                top_rule = max(stats.rule_block_counts.items(), key=lambda kv: kv[1])
                candidates.append(f"Most frequent gate blocker: {top_rule[0]} ({top_rule[1]} candidates skipped).")
    else:
        if stats.closed_trades < 50:
            candidates.append(
                f"Sample size is {stats.closed_trades}/50 closed trades; treat win rate ({stats.hit_rate_pct:.1f}%) and avg R ({stats.avg_r:+.2f}R) as noisy."
            )
        else:
            candidates.append(
                f"Across {stats.closed_trades} closed trades: hit rate {stats.hit_rate_pct:.1f}%, avg R {stats.avg_r:+.2f}R (wins {stats.avg_win_r:+.2f}R vs losses {stats.avg_loss_r:+.2f}R)."
            )
        if stats.stop_hit_count > stats.target_hit_count and stats.closed_trades >= 5:
            candidates.append(
                f"Stops triggered {stats.stop_hit_count} times vs {stats.target_hit_count} targets; review entry timing and ATR stop buffer."
            )
        if stats.time_exit_count > (stats.closed_trades * 0.4) and stats.closed_trades >= 5:
            candidates.append(
                f"{stats.time_exit_count}/{stats.closed_trades} trades closed on horizon time exit; catalysts may need longer holding windows."
            )
        if stats.rule_block_counts:
            top_rule = max(stats.rule_block_counts.items(), key=lambda kv: kv[1])
            candidates.append(f"Most frequent gate blocker: {top_rule[0]} ({top_rule[1]} candidates skipped).")

    deduped: list[str] = []
    seen: set[str] = set()
    for line in candidates:
        norm = line.strip().lower()
        if not norm or norm in seen or norm in prev_set:
            continue
        seen.add(norm)
        deduped.append(line.strip())
        if len(deduped) >= 5:
            break
    return deduped


def _near_miss_cohort(near_misses: dict[str, Any] | None, rule_id: str) -> dict[str, Any] | None:
    if not near_misses:
        return None
    for c in near_misses.get("cohorts") or []:
        if c.get("rule_id") == rule_id:
            return c
    return None


def generate_rule_proposals(
    stats: ReviewStats,
    current_min_rr: float = 2.0,
    current_min_score: float = 3.5,
    *,
    current_event_window_days: int = 2,
    current_stop_method: str = "swing_low_or_atr",
    near_misses: dict[str, Any] | None = None,
    blockers: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Propose whitelisted rule adjustments (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`)
    ONLY when backed by evidence:
      - closed_trades >= 20, OR
      - a near-miss cohort for that rule has sample_size >= 30 with positive avg_r >= 0.35.
    Proposals are NEVER auto-applied and always carry the evaluation-clock reset warning.
    """
    proposals: list[dict[str, Any]] = []
    has_closed_sample = stats.closed_trades >= 20

    # Index strategy-caused failure counts so data failures NEVER turn into rule proposals
    rule_meta: dict[str, dict[str, Any]] = {}
    if blockers and isinstance(blockers.get("rules"), list):
        for r in blockers["rules"]:
            if isinstance(r, dict) and r.get("rule_id"):
                rule_meta[str(r["rule_id"])] = r

    def _is_data_dominated(rule_id: str) -> bool:
        rm = rule_meta.get(rule_id)
        return bool(rm and rm.get("primary_cause") == "data")

    # 1. MIN_SCORE (G8)
    nm_g8 = _near_miss_cohort(near_misses, "G8")
    if has_closed_sample and stats.avg_r < 0.0 and current_min_score < 3.8:
        proposals.append({
            "key": "MIN_SCORE",
            "current_value": str(current_min_score),
            "proposed_value": str(round(current_min_score + 0.25, 2)),
            "rationale": (
                f"Average R is {stats.avg_r:+.2f}R over {stats.closed_trades} trades; "
                f"raising MIN_SCORE filters marginal setups. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "closed_trades", "closed_trades": stats.closed_trades, "avg_r": stats.avg_r},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })
    elif (
        not _is_data_dominated("G8")
        and nm_g8
        and int(nm_g8.get("sample_size") or 0) >= 30
        and float(nm_g8.get("avg_r") or 0.0) >= 0.35
        and current_min_score > 3.0
    ):
        proposals.append({
            "key": "MIN_SCORE",
            "current_value": str(current_min_score),
            "proposed_value": str(round(current_min_score - 0.25, 2)),
            "rationale": (
                f"Near-miss G8 cohort (n={nm_g8['sample_size']}, counterfactual avg R {nm_g8['avg_r']:+.2f}R, "
                f"hit rate {nm_g8['hit_rate_pct']}%) suggests MIN_SCORE may be over-filtering. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "near_miss", "label": "counterfactual, not real P&L", **nm_g8},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })

    # 2. MIN_RR (G6)
    nm_g6 = _near_miss_cohort(near_misses, "G6")
    if has_closed_sample and stats.hit_rate_pct < 40.0 and current_min_rr < 2.5:
        proposals.append({
            "key": "MIN_RR",
            "current_value": str(current_min_rr),
            "proposed_value": str(round(current_min_rr + 0.25, 2)),
            "rationale": (
                f"Hit rate is {stats.hit_rate_pct:.1f}%; requiring higher net R:R improves expectancy. "
                f"{RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "closed_trades", "closed_trades": stats.closed_trades, "hit_rate_pct": stats.hit_rate_pct},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })
    elif (
        not _is_data_dominated("G6")
        and nm_g6
        and int(nm_g6.get("sample_size") or 0) >= 30
        and float(nm_g6.get("avg_r") or 0.0) >= 0.35
        and current_min_rr > 1.5
    ):
        proposals.append({
            "key": "MIN_RR",
            "current_value": str(current_min_rr),
            "proposed_value": str(round(current_min_rr - 0.25, 2)),
            "rationale": (
                f"Near-miss G6 cohort (n={nm_g6['sample_size']}, counterfactual avg R {nm_g6['avg_r']:+.2f}R, "
                f"hit rate {nm_g6['hit_rate_pct']}%) suggests MIN_RR may be rejecting positive setups. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "near_miss", "label": "counterfactual, not real P&L", **nm_g6},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })

    # 3. EVENT_WINDOW_DAYS (G10) — strategy-caused event blocks only (never calendar-unreadable data blocks)
    nm_g10 = _near_miss_cohort(near_misses, "G10")
    if (
        not _is_data_dominated("G10")
        and nm_g10
        and int(nm_g10.get("sample_size") or 0) >= 30
        and float(nm_g10.get("avg_r") or 0.0) >= 0.35
        and current_event_window_days > 1
    ):
        proposals.append({
            "key": "EVENT_WINDOW_DAYS",
            "current_value": str(current_event_window_days),
            "proposed_value": str(current_event_window_days - 1),
            "rationale": (
                f"Near-miss G10 cohort (n={nm_g10['sample_size']}, counterfactual avg R {nm_g10['avg_r']:+.2f}R) "
                f"from strategy-caused event blocks suggests tightening EVENT_WINDOW_DAYS buffer. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "near_miss", "label": "counterfactual, not real P&L", **nm_g10},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })

    # 4. STOP_METHOD (G7 / high stop-out rate)
    nm_g7 = _near_miss_cohort(near_misses, "G7")
    stop_rate = (stats.stop_hit_count / stats.closed_trades) if stats.closed_trades > 0 else 0.0
    if has_closed_sample and stop_rate > 0.65 and current_stop_method != "atr_only":
        proposals.append({
            "key": "STOP_METHOD",
            "current_value": current_stop_method,
            "proposed_value": "atr_only",
            "rationale": (
                f"Stops hit on {stats.stop_hit_count}/{stats.closed_trades} trades ({stop_rate * 100:.1f}%); "
                f"switching to atr_only avoids tight swing-low stop-outs. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {
                "basis": "closed_trades",
                "closed_trades": stats.closed_trades,
                "stop_hit_count": stats.stop_hit_count,
                "stop_rate_pct": round(stop_rate * 100.0, 1),
            },
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })
    elif (
        not _is_data_dominated("G7")
        and nm_g7
        and int(nm_g7.get("sample_size") or 0) >= 30
        and float(nm_g7.get("avg_r") or 0.0) >= 0.35
        and current_stop_method != "atr_only"
    ):
        proposals.append({
            "key": "STOP_METHOD",
            "current_value": current_stop_method,
            "proposed_value": "atr_only",
            "rationale": (
                f"Near-miss G7 cohort (n={nm_g7['sample_size']}, counterfactual avg R {nm_g7['avg_r']:+.2f}R) "
                f"suggests testing atr_only stop method. {RESET_CLOCK_WARNING}"
            ),
            "evidence": {"basis": "near_miss", "label": "counterfactual, not real P&L", **nm_g7},
            "reset_clock_warning": RESET_CLOCK_WARNING,
        })

    return [p for p in proposals if p["key"] in WHITELISTED_OVERRIDE_KEYS]

