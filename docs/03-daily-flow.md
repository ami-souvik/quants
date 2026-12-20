# 03 · Daily Flow (Steps 0–6)

> Answers: Exactly what happens in the 18:15 IST post-close run from preflight to publish.  
> Verified against commit: `82daa34` (Phase 1)

## Post-Close Pipeline (`python -m trader.daily_run`)

| Step | Module | Reads | Writes | Emits |
| --- | --- | --- | --- | --- |
| **0. Preflight** | `trader/orchestration/steps/preflight.py` | `profile`, `rule_overrides`, `lessons`, `nav_history`, `positions`, `pending_orders`, reference bar | — | `DATA_STALE` (if ref bar missing) |
| **1. Settle Orders** | `trader/orchestration/steps/settle_orders.py` | `pending_orders` (`QUEUED`), session open bar | `pending_orders` (`FILLED`/`EXPIRED`), `trades`, `positions` | `FILL_BUY`, `ORDER_EXPIRED` |
| **2. Exits** | `trader/orchestration/steps/exits_step.py` | Open `positions`, daily OHLC bars | `positions` (closed), `trades` (`EXIT`) | `STOP_HIT`, `TARGET_HIT`, `TIME_EXIT` |
| **3. Mark to Market** | `trader/orchestration/steps/mark.py` | Open `positions`, holding close prices | `nav_history` | `CIRCUIT_BREAKER`, `WEEKLY_LOSS_BRAKE` |
| **4. Discover & Research** | `trader/orchestration/runner.py`, `graph.py` | `nse500.csv`, OHLCV, RSS news, FII/DII | `decisions` | — |
| **5. Levels, Gate, Queue** | `levels/calculator.py`, `autopilot/gate.py` | Research outputs, ledger, `calendar.py`, `restrictions.py` | `gate_results`, `pending_orders` (`QUEUED`) | — |
| **6. Publish** | `runner.py`, `steps/publish.py`, `storage/report.py`, `alerts/slack.py` | Run state, ledger, metrics, funnel | `research_reports`, `watchlist_entries`, `run_funnel`, `daily_reports`, `portfolio_metrics` | `DIGEST_POST_CLOSE` (includes daily funnel line) |

## Failure, Reruns & Catch-Up

- **Stale data**: If Step 0 finds no bar for `trade_date` on the reference symbol, it emits `DATA_STALE` and aborts without marking the run complete.
- **Idempotent reruns**: `pending_orders` transitions use `WHERE id = %s AND status = 'QUEUED' RETURNING *`, `daily_run_already_completed` skips completed dates, and `alerts.dedupe_key` prevents duplicate Slack messages.
- **Catch-up**: If up to 5 prior trading days were missed, `runner.py` runs Steps 0–3 only for each missed date (oldest first) before running Steps 0–6 for today. Beyond 5 missed days, it emits `RUN_FAILED`.

## Worked Example (Order → Fill → Exit)

1. **Day 1 (`2026-06-02` 18:15 IST)**: `TCS` passes G1–G14 with `entry_low=₹3,800`, `entry_high=₹3,850`, `stop=₹3,700`, `target1=₹4,150`, `qty=66` (from 1% risk on ₹10,00,000 = ₹10,000 ÷ ₹150 = 66 shares). Step 5 inserts a `QUEUED` order. Cash is unchanged.
2. **Day 2 (`2026-06-03` 18:15 IST)**: `TCS` opens at `₹3,820` (within `entry_high * 1.015 = ₹3,907.75` and above `stop`). Step 1 fills at `3820 * 1.0003 = ₹3,821.15`, deducts `₹2,52,195.90` + regulatory delivery charges (slippage is already in the fill price), opens the position, and emits `FILL_BUY`.
3. **Day 5 (`2026-06-06` 18:15 IST)**: `TCS` hits `high=₹4,160` (`>= target1`). Step 2 exits at `₹4,150 * 0.9997 = ₹4,148.76`, credits proceeds, marks the position `TARGET_HIT` (`r_multiple=+2.18R`), and emits `TARGET_HIT`.

## Where in code
- [daily_run.py](file:///Users/macbookair/Documents/projects/quants/trader/daily_run.py)
- [runner.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/runner.py)
- [preflight.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/steps/preflight.py)
- [settle_orders.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/steps/settle_orders.py)
- [exits_step.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/steps/exits_step.py)
- [mark.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/steps/mark.py)
