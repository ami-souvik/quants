# 10 · Operations & Runbook

> Answers: How to pause autopilot, rerun a day, backfill missed days, and rotate secrets.  
> Verified against commit: `e433379` (Phase 5)

## 1. Pause Autopilot Immediately
Any of the following stops new entries immediately (exits and alerts continue):
1. **Dashboard**: Open `/profile`, uncheck **Autopilot paper trading**, and click **Save profile**.
2. **API**: `POST /api/autopilot` with `{"enabled": false}`.
3. **Env**: Set `AUTOPILOT_ENABLED=false` in GitHub Actions secrets/vars or `.env`.

## 2. Rerun a Failed Job or Backfill
Jobs are idempotent (`daily_run_already_completed`, guarded `pending_orders` transitions, `alerts.dedupe_key`):
- **GitHub Actions**: Actions → **Post-Close Daily Pipeline** → **Run workflow**.
- **CLI**: `TRADE_DATE=2026-06-02 DRY_RUN=false .venv/bin/python -m trader.daily_run`

## 3. Catch-Up for Missed Days
If up to 5 prior trading days have no completed run, `runner.py` automatically runs Steps 0–3 (oldest first) for each missed day before running today's full 6 steps. Beyond 5 missed days, it emits `RUN_FAILED`.

## 4. Rotate Secrets
Update `SLACK_WEBHOOK_URL`, `DATABASE_URL`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `BETTER_AUTH_SECRET`, and `CRON_SECRET` in GitHub Actions Secrets, Vercel Environment Variables, and local `.env` / `dashboard/.env.local`.

## 5. Run a Second Isolated Instance
Set `INSTANCE_ID=rules_baseline` (default `main`) on a second runner and dashboard deployment sharing the same Postgres database.

## Where in code
- [runner.py](file:///Users/macbookair/Documents/projects/quants/trader/orchestration/runner.py)
- [daily_run.py](file:///Users/macbookair/Documents/projects/quants/trader/daily_run.py)
