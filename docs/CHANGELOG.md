# Changelog

## Pass 2 baseline

Verified against commit `36c895b` (with uncommitted holiday/Slack fixes in working tree).

### Baseline checks
- `pytest`: **221 passed** in 1.11s (`.venv/bin/pytest -q`)
- `ruff check .`: **74 errors** (unused imports, ambiguous `l` loop variables, undefined `_upload_log` in `trader/daily_run.py:89,93`)
- `dashboard`: `npm run type-check`, `npm run lint` (0 warnings/errors), `npm run build` (12/12 static pages) all **passed**
- Line counts: `trader/orchestration/runner.py` (1092 lines), `trader/orchestration/graph.py` (547 lines)

### Gap table re-verification (A–K)

| # | Gap | Status at Pass 2 start | Evidence |
| --- | --- | --- | --- |
| A | `run_daily` loops over fixed 15-stock `UNIVERSE` | **Resolved in `36c895b`, needs step split** | `runner.py` now scans `get_liquid_universe()`, but is still a 1092-line monolith instead of `orchestration/steps/`. |
| B | Runner never loads `pending_orders` or calls `fill_pending_order` | **Resolved in `36c895b`** | `runner.py` Step 1 calls `get_pending_orders` & `fill_pending_order`; needs guarded `WHERE status='QUEUED'` transition & no-data expiry. |
| C | Runner never calls `evaluate_exit_bars` or `execute_exit` | **Resolved in `36c895b`** | `runner.py` Step 2 calls both; needs stop-out date tracking for G12 cooldown & catch-up loop. |
| D | Runner never calls `scan_candidates`, `ScorecardAgent`, `compute_levels_and_size`, `evaluate_autopilot_gate`, `rank_and_select_candidates` | **Resolved in `36c895b`** | `runner.py` Steps 4–5 call all of them; needs LLM budget stop-early & `expires_on`. |
| E | `ledger_execute_node` calls `ledger.simulate_fill` at `close_price` | **Partially open** | `graph.py:352-392` still has `ledger_execute_node` calling `simulate_fill` for `EXIT`; node must be removed completely. |
| F | Overdue auto-exit in `runner.py` uses `simulate_fill` at close | **Resolved in `36c895b`** | `is_overdue` block removed from `runner.py`; Step 2 `evaluate_exit_bars` handles time exits. |
| G | `get_ticker(symbol).sector` in `ledger/paper_trade.py` | **Confirmed open** | `paper_trade.py:181,460,576` still call `get_ticker(ticker).sector` (falls back to `"Unknown"` on `ValueError` instead of `get_ticker_meta`). |
| H | `api/routes/decisions.py` and `discovery/universe.py` import `UNIVERSE` | **Confirmed open** | `decisions.py:22` (unused import) and `discovery/universe.py:14,29` import `UNIVERSE`. |
| I | No Slack events emitted from post-close run | **Partially open** | `runner.py` emits `FILL_BUY`, `ORDER_EXPIRED`, `STOP_HIT`, `TARGET_HIT`, `TIME_EXIT`, `DIGEST_POST_CLOSE`; missing `CIRCUIT_BREAKER`, `WEEKLY_LOSS_BRAKE`, `DATA_STALE`, `RUN_FAILED`. |
| J | `is_restricted` hard-coded `False` | **Confirmed open** | `runner.py:597,731` pass `is_restricted=False`. |
| K | Stale docs (`CLAUDE.md`, `daily_run.py` docstring) | **Confirmed open** | `daily_run.py` docstring still says ECS Fargate / 17:00 IST / S3; `CLAUDE.md` describes Docker/Redis/DynamoDB/ECS. |
