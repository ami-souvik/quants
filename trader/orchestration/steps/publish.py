"""
Purpose: Step 6 — persist research reports, watchlist, positions, daily report, metrics, and send alerts.
Reads: run_state, ledger, nav_snapshot, pending alerts.
Writes: research_reports, watchlist_entries, positions, daily_reports, portfolio_metrics.
Emits: DIGEST_POST_CLOSE (+ batched event alerts).
Called by: trader/orchestration/runner.py
Docs: docs/03-daily-flow.md, docs/06-alerts.md
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from trader.alerts.slack import AlertEvent, send, send_batch
from trader.ledger.paper_trade import NAVSnapshot, PaperTradingLedger

logger = logging.getLogger(__name__)


def run_publish_step(
    *,
    trade_date: str,
    ledger: PaperTradingLedger,
    nav_snap: NAVSnapshot,
    research_records: list[dict[str, Any]],
    watchlist_records: list[dict[str, Any]],
    alert_events: list[AlertEvent],
    run_state: dict[str, Any],
    macro_ctx: dict[str, Any],
    fii_dii: dict[str, Any],
    nifty_close: float,
    started_at: str,
    run_errors: list[str],
    db: Any,
    persist_positions_fn: Callable[[PaperTradingLedger, str], None],
    persist_metrics_fn: Callable[[], None],
    build_report_fn: Callable[..., dict[str, Any]],
    persist_report_fn: Callable[[dict[str, Any]], None],
    is_holiday_fn: Callable[[str], bool] | None = None,
    dry_run: bool = False,
    run_funnel_row: dict[str, Any] | None = None,
) -> None:
    """
    Persist Step 4/5/6 artifacts and emit batched Slack alerts + post-close digest.
    Marks the daily report last so crashes before this point are safely retried.
    """
    for rec in research_records:
        try:
            db.put_research_report(rec)
        except Exception as exc:
            logger.warning("[step6] Failed to persist research_report for %s: %s", rec.get("symbol"), exc)

    for wl in watchlist_records:
        try:
            db.put_watchlist_entry(wl)
        except Exception as exc:
            logger.warning("[step6] Failed to persist watchlist_entry for %s: %s", wl.get("symbol"), exc)

    persist_positions_fn(ledger, trade_date)

    if not dry_run:
        persist_metrics_fn()

    if run_funnel_row and hasattr(db, "put_run_funnel"):
        try:
            db.put_run_funnel(run_funnel_row)
        except Exception as exc:
            logger.warning("[step6] Failed to persist run_funnel for %s (non-fatal): %s", trade_date, exc)

    try:
        report = build_report_fn(
            run_state=run_state,
            macro_ctx=macro_ctx,
            fii_dii=fii_dii,
            nifty_close=nifty_close,
            started_at=started_at,
            run_errors=run_errors,
        )
        persist_report_fn(report)
    except Exception as exc:
        logger.error("[step6] Failed to build/persist daily report: %s", exc)

    holiday_kw = {"is_holiday_fn": is_holiday_fn} if is_holiday_fn else {}
    if alert_events:
        send_batch(alert_events, **holiday_kw)

    near_stop_syms = [
        p.ticker for p in ledger.positions.values()
        if p.qty > 0 and p.stop_loss_price > 0 and p.current_price > 0
        and ((p.current_price - p.stop_loss_price) / p.current_price) <= 0.015
    ]
    funnel_line = ""
    if run_funnel_row:
        scanned = run_funnel_row.get("universe_symbols_with_bars") or 0
        cands = run_funnel_row.get("scan_candidates") or 0
        res_cnt = run_funnel_row.get("researched") or 0
        buys = run_funnel_row.get("pm_buy") or 0
        passed = run_funnel_row.get("gate_passed") or 0
        queued = run_funnel_row.get("queued") or 0
        top_blocker = run_funnel_row.get("top_blocker") or ""
        blocker_note = f" (top blocker {top_blocker})" if top_blocker and passed == 0 else ""
        funnel_line = (
            f"Scanned {scanned} · {cands} candidates · {res_cnt} researched · "
            f"{buys} BUY proposals · {passed} passed gate{blocker_note} · {queued} queued"
        )

    send(AlertEvent(
        kind="DIGEST_POST_CLOSE",
        severity="INFO",
        run_date=trade_date,
        payload={
            "nav_inr": nav_snap.nav_inr,
            "daily_return_pct": nav_snap.daily_return_pct,
            "cumulative_return_pct": nav_snap.cumulative_return_pct,
            "drawdown_pct": nav_snap.drawdown_pct,
            "open_positions": nav_snap.open_positions,
            "near_stop": ", ".join(near_stop_syms) if near_stop_syms else "none",
            **({"funnel_line": funnel_line} if funnel_line else {}),
        },
    ), **holiday_kw)
