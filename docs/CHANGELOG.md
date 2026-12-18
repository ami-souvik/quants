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

---

## Weekly Review v2 Diagnostic Pass (Phase 0 baseline)

Verified against commit `16c31bb` (`main`). Note: migration `006_gate_evaluations_and_run_context.sql` already exists (added in `57434b0`), so new additive migration is `007_weekly_review_diagnostics.sql`.

### Baseline checks
- `pytest`: **280 passed** in 1.72s (`.venv/bin/pytest trader/tests -q`)
- `ruff check trader`: **61 pre-existing errors** (unused imports, ambiguous `l` loop vars)
- `dashboard`: `npm run type-check`, `npm run lint` (0 warnings/errors), `npm run build` (12/12 static pages) all **passed**

### Section 3 gap re-verification (1–6)

| # | Finding | Status at start | Evidence |
| --- | --- | --- | --- |
| 1 | Re-running `weekly_review` inserts duplicate `lessons` and `rule_proposals` rows | **Confirmed open** | `trader/storage/postgres.py:958-966` (`insert_lesson`) and `978-986` (`insert_rule_proposal`) perform plain `INSERT` with no hash key or `ON CONFLICT`. Only `alerts` has `dedupe_key`. |
| 2 | Proposal generator only implements `MIN_SCORE` and `MIN_RR`, though four keys are whitelisted | **Confirmed open** | `trader/config/rules.py:24-29` whitelists `MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`; `trader/review/analyzer.py:113-140` only emits `MIN_SCORE` and `MIN_RR`. |
| 3 | Docs claim "LLM + deterministic" and Nifty comparison in review; code is pure Python and benchmark is computed on `/review` | **Confirmed open** | `dashboard/content/how-it-works.md:38` says "LLM + Deterministic Code" and Nifty comparison; `dashboard/lib/supabase-data.ts:1008-1020` computes Nifty return in TypeScript. `trader/weekly_review.py` is pure Python with no benchmark calculation. |
| 4 | Schedule is `10:13 IST Saturday` (`43 4 * * 6` UTC in `weekly_review.yml`, `13 10 * * 6` in `dashboard/vercel.json`) but docs say `10:00` | **Confirmed open** | `docs/02-architecture.md:12,23`, `docs/06-alerts.md:23`, `docs/MOCK_E2E_GUIDE.md:52`, `trader/weekly_review.py:2`, and `dashboard/components/LessonList.tsx:13` all say `10:00`; `docs/12-evaluation.md` omits the schedule. (`dashboard/content/how-it-works.md:25` already says `10:13`.) |
| 5 | `weekly_review.yml` passes unused LLM keys and model names | **Confirmed open** | `.github/workflows/weekly_review.yml:33-34,39-48` passes `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, and all 6 `AGENT_MODEL_*` env vars, none of which `trader/weekly_review.py` reads. |
| 6 | Review reads only closed positions, so it is blind when there are none | **Confirmed open** | `trader/weekly_review.py:44-64` reads only `closed_positions` and `gate_results` (for block counts); it does not read `run_funnel`, `gate_evaluations`, `research_reports`, `watchlist_entries`, `pending_orders`, `nav_history`, `bhavcopy_bars`, `daily_reports`, or `alerts`. |
