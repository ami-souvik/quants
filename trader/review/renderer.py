"""
Purpose: Headline verdict builder, deterministic Markdown report renderer, and optional LLM narrative helper.
Reads: completed weekly diagnostic report dict.
Writes: none. LLM narrative is strictly off by default (WEEKLY_REVIEW_LLM_NARRATIVE=false).
Docs: docs/13-weekly-review.md, docs/DECISIONS.md
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


def build_headline_verdict(report: dict[str, Any]) -> str:
    """Build a concise one-line verdict suitable for Slack and the /review banner."""
    perf = report.get("performance") or {}
    funnel = report.get("funnel") or {}
    blockers = report.get("blockers") or {}
    totals = funnel.get("totals") or {}

    closed = int(totals.get("closed") or 0)
    filled = int(totals.get("filled") or 0)
    if closed == 0 and filled == 0:
        trade_part = "0 trades"
    else:
        trade_part = f"{filled} filled · {closed} closed"

    biggest = funnel.get("biggest_drop") or {}
    drop_part = f"biggest drop: {biggest.get('to', 'none')}" if biggest else "no drop data"
    top_b = blockers.get("top_blocker") or {}
    if top_b:
        blocker_part = f"top blocker {top_b['rule_id']}, {top_b['primary_cause']}-caused"
    else:
        blocker_part = "no gate blocks"
    if closed > 0:
        return f"{trade_part} · avg R {perf.get('avg_r', 0):+.2f}R · {drop_part} · {blocker_part}"
    return f"{trade_part} · {drop_part} · {blocker_part}"


def render_report_md(report: dict[str, Any]) -> str:
    """Render a complete deterministic Markdown weekly diagnostic report."""
    verdict = report.get("verdict") or build_headline_verdict(report)
    week_start = report.get("week_start", "")
    week_end = report.get("week_end", "")
    funnel = report.get("funnel") or {}
    blockers = report.get("blockers") or {}
    sensitivity = report.get("sensitivity") or {}
    near_misses = report.get("near_misses") or {}
    agents = report.get("agents") or {}
    health = report.get("data_health") or {}
    perf = report.get("performance") or {}
    clock = report.get("eval_clock") or {}
    cfg_diff = report.get("config_diff") or {}
    regime = report.get("regime") or {}
    findings = report.get("findings") or []

    lines: list[str] = [
        f"# Weekly Diagnostic Review ({week_start} to {week_end})",
        "",
        f"**Verdict:** {verdict}",
        "",
        "## Findings",
    ]
    if not findings:
        lines.append("- No alerts or anomalies triggered this week.")
    else:
        for f in findings:
            lines.append(f"- **[{f.get('severity', 'INFO')}] {f.get('id')}** — {f.get('title')}: {f.get('evidence')}")

    lines.extend(["", "## Pipeline Funnel"])
    for st in funnel.get("stages") or []:
        conv = f" ({st['conversion_from_prev_pct']}%)" if st.get("conversion_from_prev_pct") is not None else ""
        lines.append(f"- {st['label']}: **{st['count']}**{conv}")
    if funnel.get("source") != "run_funnel":
        lines.append(f"- _Note: {funnel.get('recorded_note') or 'run_funnel not recorded before this change.'}_")

    lines.extend(["", "## Gate Blockers (Data vs Strategy)"])
    if not blockers.get("rules"):
        lines.append("- No gate evaluations blocked.")
    else:
        lines.append("| Rule | Fails | Share | Sole | Data | Strategy | Primary |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: | --- |")
        for r in blockers["rules"]:
            lines.append(
                f"| {r['rule_id']} ({r['name']}) | {r['fail_count']} | {r['share_pct']:.1f}% | "
                f"{r['sole_blocker_count']} | {r['data_count']} | {r['strategy_count']} | {r['primary_cause']} |"
            )

    lines.extend(["", "## Sensitivity (Information Only)"])
    for rid, rinfo in (sensitivity.get("rules") or {}).items():
        dist = rinfo.get("distribution") or {}
        if dist.get("count"):
            lines.append(
                f"- **{rid}** ({rinfo.get('label')}): min={dist['min']}, p10={dist['p10']}, "
                f"med={dist['median']}, p90={dist['p90']}, max={dist['max']}"
            )

    lines.extend(["", "## Near-Miss Counterfactuals (counterfactual, not real P&L)"])
    if not near_misses.get("cohorts"):
        lines.append("- No near-miss candidates replayed.")
    else:
        for c in near_misses["cohorts"]:
            lines.append(
                f"- **{c['rule_id']}** (n={c['sample_size']}): hit={c['hit_rate_pct']}%, "
                f"avg_R={c['avg_r']}, +3d={c['fwd_3d_pct']}%, +5d={c['fwd_5d_pct']}%, +10d={c['fwd_10d_pct']}% ({c['note']})"
            )

    lines.extend([
        "",
        "## Agent Behaviour",
        f"- Researched: {agents.get('candidates_researched', 0)} | PM votes: {agents.get('pm_votes', {})} | Agreement: {agents.get('pm_agreement', {})}",
        f"- Fallbacks: {agents.get('fallback_count', 0)} ({agents.get('fallback_rate_pct', 0.0):.1f}%) | Cost: ${agents.get('cost_total_usd', 0.0):.4f}",
        "",
        "## Data & Infrastructure Health",
        f"- Completed expected days: {health.get('completed_days', 0)}/{health.get('expected_trading_days', 0)} | Missed: {health.get('missed_days', [])}",
        f"- Fallback days: {health.get('fallback_days', 0)} | DATA_STALE events: {health.get('stale_events', 0)} | Alerts sent/failed: {health.get('alerts_sent', 0)}/{health.get('alerts_failed', 0)}",
        "",
        "## Market Regime (Context Only)",
        f"- Label: {regime.get('label', 'INSUFFICIENT_DATA')} | Nifty vs 20D/50D: {regime.get('nifty_vs_sma20_pct')}% / {regime.get('nifty_vs_sma50_pct')}%",
        f"- % above 50D SMA: {regime.get('pct_above_50d_sma')}% | % at 20D high: {regime.get('pct_at_20d_high')}%",
        "",
        "## Portfolio & Evaluation Clock",
        f"- {perf.get('summary_note', '')}",
        f"- Evaluation clock: {clock.get('closed_trades', 0)}/{clock.get('target_trades', 50)} trades, "
        f"{clock.get('trading_days_elapsed', 0)}/{clock.get('target_days', 60)} days, "
        f"projected: {clock.get('projection_label', 'not estimable')}.",
        "",
        "## Configuration Diff",
        f"- Changed: {bool(cfg_diff.get('changed'))} ({len(cfg_diff.get('changes') or [])} changes)",
        "",
    ])
    return "\n".join(lines)


def maybe_generate_narrative(
    report: dict[str, Any],
    *,
    enabled: bool | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """
    Optional plain-language LLM narrative summary of the computed report JSON.
    Strictly OFF by default (`WEEKLY_REVIEW_LLM_NARRATIVE=false`).
    Never modifies any number, finding, or proposal. Returns None if disabled or on any error.
    """
    is_on = (
        enabled
        if enabled is not None
        else os.environ.get("WEEKLY_REVIEW_LLM_NARRATIVE", "false").lower() in ("1", "true", "yes")
    )
    if not is_on:
        return None

    try:
        import litellm

        chosen_model = model or os.environ.get("WEEKLY_REVIEW_NARRATIVE_MODEL", "google/gemini-2.5-flash")
        payload_str = json.dumps(
            {
                "week_start": report.get("week_start"),
                "week_end": report.get("week_end"),
                "verdict": report.get("verdict"),
                "findings": report.get("findings"),
                "funnel_totals": (report.get("funnel") or {}).get("totals"),
                "top_blockers": ((report.get("blockers") or {}).get("rules") or [])[:5],
                "performance": report.get("performance"),
                "eval_clock": report.get("eval_clock"),
                "regime": report.get("regime"),
            },
            default=str,
        )
        resp = litellm.completion(
            model=chosen_model.replace("google/", "gemini/"),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Summarize this deterministic weekly trading diagnostic JSON in 3 short sentences. "
                        "Use ONLY numbers present in the JSON. Do not invent facts, advice, or rule changes."
                    ),
                },
                {"role": "user", "content": payload_str},
            ],
            temperature=0.0,
            max_tokens=220,
        )
        text = resp.choices[0].message.content.strip()
        return {
            "generated": True,
            "label": "Generated narrative (non-authoritative; deterministic figures above are source of truth)",
            "model": chosen_model,
            "text": text,
        }
    except Exception as exc:
        logger.warning("[weekly_review] Optional LLM narrative failed (ignored): %s", exc)
        return None
