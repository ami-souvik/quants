"""
Read-only state integrity audit CLI.

Reports database anomalies needing manual review before/after applying migrations 009-011:
  - positions with status='OPEN' but qty=0 or is_closed=TRUE
  - duplicate OPEN positions per (instance_id, ticker)
  - closed positions missing exit_date, exit_price, realised_pnl_inr, or r_multiple
  - duplicate trades (same instance_id, date, ticker, side, qty, price)
  - orphaned trades (ticker has no position row in same instance)
  - nav_history rows with >3 calendar-day gap from prior row, NULL peak_nav_inr, or positive drawdown_pct
  - pending_orders stuck in QUEUED older than 2 calendar days

Strictly read-only (SELECT queries only). Never modifies any row.
Usage:
  python -m trader.scripts.audit_state [--instance main] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from trader.config.settings import get_settings
from trader.storage import postgres


def run_audit(instance_id: str | None = None) -> dict[str, Any]:
    inst = instance_id or get_settings().instance_id
    findings: dict[str, Any] = {"instance_id": inst}

    with postgres._get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ticker, qty, is_closed, status, entry_date::text
                FROM positions
                WHERE instance_id = %s
                  AND status = 'OPEN'
                  AND (qty = 0 OR is_closed = TRUE)
                ORDER BY ticker;
                """,
                (inst,),
            )
            findings["open_status_with_zero_qty_or_closed"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT ticker, COUNT(*) AS cnt
                FROM positions
                WHERE instance_id = %s AND status = 'OPEN'
                GROUP BY ticker
                HAVING COUNT(*) > 1;
                """,
                (inst,),
            )
            findings["duplicate_open_positions"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT ticker, status, entry_date::text, exit_date::text, exit_price, realised_pnl_inr, r_multiple
                FROM positions
                WHERE instance_id = %s
                  AND is_closed = TRUE
                  AND (exit_date IS NULL OR exit_price IS NULL OR realised_pnl_inr IS NULL OR r_multiple IS NULL)
                ORDER BY entry_date DESC;
                """,
                (inst,),
            )
            findings["closed_positions_missing_exit_fields"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT date::text, ticker, side, qty, price, COUNT(*) AS cnt
                FROM trades
                WHERE instance_id = %s
                GROUP BY date, ticker, side, qty, price
                HAVING COUNT(*) > 1
                ORDER BY date DESC, ticker;
                """,
                (inst,),
            )
            findings["duplicate_trades"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT t.trade_id, t.date::text, t.ticker, t.side, t.qty, t.price
                FROM trades t
                LEFT JOIN positions p
                  ON p.instance_id = t.instance_id AND p.ticker = t.ticker
                WHERE t.instance_id = %s AND p.ticker IS NULL
                ORDER BY t.date DESC;
                """,
                (inst,),
            )
            findings["orphaned_trades"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT date::text, prev_date::text, (date - prev_date) AS gap_days, drawdown_pct
                FROM (
                    SELECT date,
                           LAG(date) OVER (ORDER BY date ASC) AS prev_date,
                           drawdown_pct
                    FROM nav_history
                    WHERE instance_id = %s
                ) s
                WHERE (prev_date IS NOT NULL AND (date - prev_date) > 3)
                   OR drawdown_pct > 0
                ORDER BY date DESC;
                """,
                (inst,),
            )
            findings["nav_gaps_or_positive_drawdown"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

            try:
                cur.execute(
                    """
                    SELECT date::text, nav_inr
                    FROM nav_history
                    WHERE instance_id = %s AND peak_nav_inr IS NULL
                    ORDER BY date DESC;
                    """,
                    (inst,),
                )
                findings["nav_missing_peak_nav_inr"] = [
                    postgres._serialize_for_json(r) for r in cur.fetchall()
                ]
            except Exception:
                findings["nav_missing_peak_nav_inr"] = "column_not_migrated_yet"

            cur.execute(
                """
                SELECT id, created_date::text, symbol, qty, status
                FROM pending_orders
                WHERE instance_id = %s
                  AND status = 'QUEUED'
                  AND created_date < (CURRENT_DATE - INTERVAL '2 days')
                ORDER BY created_date ASC;
                """,
                (inst,),
            )
            findings["stale_queued_orders"] = [
                postgres._serialize_for_json(r) for r in cur.fetchall()
            ]

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only state integrity audit for quants DB")
    parser.add_argument("--instance", dest="instance_id", default=None, help="INSTANCE_ID to inspect (default: env/main)")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Print raw JSON output")
    args = parser.parse_args(argv)

    findings = run_audit(instance_id=args.instance_id)
    if args.as_json:
        print(json.dumps(findings, indent=2, default=str))
        return 0

    print(f"=== State Integrity Audit (instance_id={findings['instance_id']}) ===")
    any_issue = False
    for key, val in findings.items():
        if key == "instance_id":
            continue
        if isinstance(val, list):
            print(f"  {key}: {len(val)}")
            for row in val[:10]:
                print(f"    - {row}")
            if val:
                any_issue = True
        else:
            print(f"  {key}: {val}")
    print("=== Status:", "ISSUES FOUND" if any_issue else "CLEAN", "===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
