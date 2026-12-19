"""
Deterministic Slack alerts (Section 7, WS7).

Alerts are produced by deterministic Python from ledger/gate/run state.
Every message starts with `PAPER` and the run date.
Slack failures NEVER break or roll back a trading run.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

import httpx

from trader.config.settings import get_settings
from trader.discovery.calendar import is_nse_holiday
from trader.storage import postgres

logger = logging.getLogger(__name__)

_HOLIDAY_ALLOWED_KINDS = frozenset({"RUN_FAILED", "DATA_STALE", "WEEKLY_REVIEW"})


@dataclass
class AlertEvent:
    kind: str
    severity: str                    # "INFO" | "ACTION" | "URGENT"
    run_date: str
    symbol: str = ""
    payload: dict[str, Any] = field(default_factory=dict)

    def dedupe_key(self, instance_id: str) -> str:
        target = self.symbol.upper() if self.symbol else "PORTFOLIO"
        return f"{instance_id}:{self.kind}:{self.run_date}:{target}"


def build_message(event: AlertEvent, dashboard_base_url: str = "") -> dict[str, Any]:
    """Build a Slack Block Kit message payload for an AlertEvent."""
    base = (dashboard_base_url or get_settings().dashboard_base_url).rstrip("/")
    header_text = f"PAPER · {event.run_date} · [{event.severity}] {event.kind}"
    p = event.payload

    lines: list[str] = []
    if event.kind == "FILL_BUY":
        sym = event.symbol or p.get("symbol", "")
        lines.append(
            f"*{sym}* filled {p.get('qty', 0)} sh @ ₹{p.get('fill_price', 0):,.2f} "
            f"(zone ₹{p.get('entry_low', 0):,.2f}–{p.get('entry_high', 0):,.2f})"
        )
        lines.append(
            f"Stop: ₹{p.get('stop', 0):,.2f} | Target 1: ₹{p.get('target1', 0):,.2f} | "
            f"Score: {p.get('score', 0):.2f}/5"
        )
        if p.get("thesis"):
            lines.append(f"Thesis: {str(p['thesis'])[:180]}")
        if base and sym:
            lines.append(f"Deep dive: {base}/stock/{sym}")
    elif event.kind in ("STOP_HIT", "TARGET_HIT", "TIME_EXIT"):
        sym = event.symbol or p.get("symbol", "")
        gap_note = " (gapped)" if p.get("gapped") else ""
        lines.append(
            f"*{sym}* {event.kind}{gap_note} @ ₹{p.get('exit_price', 0):,.2f} | "
            f"P&L: ₹{p.get('realised_pnl_inr', 0):+,.2f} ({p.get('r_multiple', 0):+.2f}R) | "
            f"Held {p.get('days_held', 0)}d"
        )
    elif event.kind == "ORDER_EXPIRED":
        lines.append(f"*{event.symbol}* order cancelled at open: {p.get('reason', 'gap rule')}")
    elif event.kind == "CIRCUIT_BREAKER":
        lines.append(f"Breaker `{p.get('breaker', '')}`: {p.get('detail', '')}")
    elif event.kind == "WEEKLY_LOSS_BRAKE":
        lines.append(
            f"Weekly loss {p.get('weekly_return_pct', 0):.2f}% exceeded limit. New entries paused until Monday."
        )
    elif event.kind == "RUN_FAILED":
        lines.append(f"Job `{p.get('job', 'daily_run')}` failed: {p.get('error', 'unknown error')}")
    elif event.kind == "DATA_STALE":
        lines.append(f"Feed `{p.get('feed', 'yfinance')}` stale (age: {p.get('age', 'unknown')})")
    elif event.kind == "GATE_DATA_UNKNOWN":
        gates = ", ".join(p.get("unknown_gates", [])) or "unknown"
        lines.append(
            f"*{p.get('candidates_with_unknown', 0)}/{p.get('total_candidates', 0)}* candidates "
            f"({p.get('pct_unknown', 0):.0f}%) had UNKNOWN gate status on: `{gates}`"
        )
    elif event.kind == "UNIVERSE_DEGRADED":
        lines.append(
            f"Screening halted for {event.run_date}: {p.get('reason', 'eligible universe below floor')}. "
            f"Eligible: {p.get('eligible_count', 0)} vs median {p.get('median_count', 0)}. Exits still managed."
        )
    elif event.kind == "DIGEST_PRE_MARKET":
        lines.append(
            f"Queued orders: {p.get('queued_count', 0)} | Watchlist candidates: {p.get('watchlist_count', 0)}"
        )
        if p.get("summary"):
            lines.append(str(p["summary"]))
    elif event.kind == "DIGEST_POST_CLOSE":
        lines.append(
            f"NAV: ₹{p.get('nav_inr', 0):,.0f} ({p.get('daily_return_pct', 0):+.2f}% day, "
            f"{p.get('cumulative_return_pct', 0):+.2f}% total) | DD: {p.get('drawdown_pct', 0):.2f}%"
        )
        lines.append(
            f"Open: {p.get('open_positions', 0)} | Near stop (≤1.5%): {p.get('near_stop', 'none')}"
        )
        if p.get("funnel_line"):
            lines.append(str(p["funnel_line"]))
    elif event.kind == "WEEKLY_REVIEW":
        if p.get("verdict"):
            lines.append(f"*{p['verdict']}*")
        if p.get("funnel_line"):
            lines.append(str(p["funnel_line"]))
        for f_line in (p.get("top_findings") or [])[:3]:
            lines.append(f"• {str(f_line)[:180]}")
        nifty_w = p.get("nifty_week_return_pct")
        nifty_txt = f"{nifty_w:+.2f}%" if isinstance(nifty_w, (int, float)) else "n/a"
        lines.append(
            f"Week: NAV {p.get('week_return_pct', 0):+.2f}% vs Nifty {nifty_txt} | "
            f"Closed: {p.get('closed_trades', 0)}/50 | Proposals: {p.get('pending_proposals', 0)}"
        )
        if p.get("eval_clock_label"):
            lines.append(f"Clock: {p['eval_clock_label']}")
        if base:
            lines.append(f"Review: {base}/review")
    else:
        lines.append(str(p.get("summary", event.kind)))

    body_text = "\n".join(lines) if lines else event.kind
    return {
        "text": f"{header_text}\n{body_text}",
        "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": header_text[:150]}},
            {"type": "section", "text": {"type": "mrkdwn", "text": body_text[:2900]}},
        ],
    }


def _post_with_retries(webhook_url: str, payload: dict[str, Any]) -> None:
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(webhook_url, json=payload)
                if resp.status_code >= 400:
                    raise RuntimeError(f"Slack HTTP {resp.status_code}: {resp.text[:200]}")
            return
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))
    if last_exc:
        raise last_exc


def send(
    event: AlertEvent,
    *,
    post_fn: Callable[[str, dict[str, Any]], None] | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
    persist: bool = True,
) -> bool:
    """
    Send a single AlertEvent to Slack with holiday filtering, dedupe, and retries.
    Never raises — logs and records error on the alerts table.
    """
    settings = get_settings()
    if is_holiday_fn(event.run_date) and event.kind not in _HOLIDAY_ALLOWED_KINDS:
        logger.info("[alerts] Skipping %s on NSE holiday %s", event.kind, event.run_date)
        return False

    dedupe_key = event.dedupe_key(settings.instance_id)
    msg = build_message(event, settings.dashboard_base_url)

    if persist:
        try:
            inserted = postgres.insert_alert(
                kind=event.kind,
                severity=event.severity,
                dedupe_key=dedupe_key,
                payload=event.payload,
                delivered=False,
            )
            if not inserted:
                logger.info("[alerts] Deduplicated alert %s", dedupe_key)
                return False
        except Exception as exc:
            logger.warning("[alerts] Failed to persist alert %s: %s", dedupe_key, exc)

    if not settings.slack_alerts_enabled or not settings.slack_webhook_url:
        return False

    sender = post_fn or _post_with_retries
    try:
        sender(settings.slack_webhook_url, msg)
        if persist:
            try:
                postgres.update_alert_delivery(dedupe_key, delivered=True, error=None)
            except Exception:
                pass
        return True
    except Exception as exc:
        logger.warning("[alerts] Slack delivery failed for %s: %s", dedupe_key, exc)
        if persist:
            try:
                postgres.update_alert_delivery(dedupe_key, delivered=False, error=str(exc))
            except Exception:
                pass
        return False


def send_batch(
    events: list[AlertEvent],
    *,
    post_fn: Callable[[str, dict[str, Any]], None] | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
    persist: bool = True,
) -> int:
    """
    Noise-controlled batch sender: if > 8 individual alerts, sends the first 5
    and 1 roll-up alert for the remaining events. Returns count delivered.
    """
    if len(events) <= 8:
        return sum(1 for ev in events if send(ev, post_fn=post_fn, is_holiday_fn=is_holiday_fn, persist=persist))

    sent = sum(1 for ev in events[:5] if send(ev, post_fn=post_fn, is_holiday_fn=is_holiday_fn, persist=persist))
    rest = events[5:]
    rollup = AlertEvent(
        kind="ROLLUP_ALERTS",
        severity="INFO",
        run_date=events[0].run_date,
        payload={
            "summary": f"{len(rest)} additional alerts suppressed: "
            + ", ".join(f"{e.kind}({e.symbol or 'PORTFOLIO'})" for e in rest[:10]),
        },
    )
    if send(rollup, post_fn=post_fn, is_holiday_fn=is_holiday_fn, persist=persist):
        sent += 1
    return sent


def send_test_message(post_fn: Callable[[str, dict[str, Any]], None] | None = None) -> tuple[bool, str | None]:
    """Send a test Slack message (used by POST /api/alerts/test)."""
    settings = get_settings()
    if not settings.slack_webhook_url:
        return False, "SLACK_WEBHOOK_URL is not configured"
    ev = AlertEvent(
        kind="TEST_ALERT",
        severity="INFO",
        run_date=date.today().isoformat(),
        payload={"summary": "Test Slack alert from Quants Autopilot."},
    )
    msg = build_message(ev, settings.dashboard_base_url)
    sender = post_fn or _post_with_retries
    try:
        sender(settings.slack_webhook_url, msg)
        return True, None
    except Exception as exc:
        return False, str(exc)
