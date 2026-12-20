# 07 · Configuration & Environment Variables

> Answers: Every env var, setting, and profile field — where it is read and where to set it.  
> Verified against commit: `f98ba35` (Phase 3)

## Environment Variables

| Variable | Default | Group | Secret? | Where Read | Where Set |
| --- | --- | --- | --- | --- | --- |
| `PAPER_TRADING_MODE` | `true` | Safety | No | `settings.py`, `daily_run.py`, `pre_market.py`, `weekly_review.py` | `.env`, GitHub Actions |
| `DRY_RUN` | `false` | Safety | No | `settings.py`, `daily_run.py` | `.env`, workflow dispatch |
| `IS_MOCK` | `false` | Safety / Dev | No | `settings.py`, `dashboard/app/layout.tsx` | `.env`, local dev |
| `NEXT_PUBLIC_IS_MOCK` | `false` | Safety / Dev | No | `dashboard/app/layout.tsx`, `supabase-data.ts` | `dashboard/.env.local` |
| `INSTANCE_ID` | `main` | Isolation | No | `settings.py`, `dashboard/lib/supabase-data.ts` | `.env`, Vercel, Actions |
| `AUTOPILOT_ENABLED` | `true` | Autopilot | No | `settings.py`, `config/rules.py` | `.env`, Actions, `/profile` |
| `AUTOPILOT_MAX_POSITION_PCT` | `0.10` | Autopilot | No | `settings.py` | `.env` |
| `INITIAL_CAPITAL_INR` | `1000000` | Autopilot | No | `settings.py`, `supabase-data.ts` | `.env`, Vercel |
| `MAX_POSITION_PCT` | `0.15` | Autopilot | No | `settings.py` | `.env` |
| `MAX_OPEN_POSITIONS` | `5` | Autopilot | No | `settings.py`, `supabase-data.ts` | `.env`, `/profile` |
| `MAX_HOLD_DAYS` | `15` | Autopilot | No | `settings.py` | `.env` |
| `CIRCUIT_BREAKER_DRAWDOWN` | `0.10` | Autopilot | No | `settings.py`, `supabase-data.ts` | `.env`, Vercel |
| `MIN_RR` | `2.0` | Gate | No | `settings.py` | `.env` / `rule_overrides` |
| `MIN_SCORE` | `3.5` | Gate | No | `settings.py` | `.env` / `rule_overrides` |
| `EVENT_WINDOW_DAYS` | `2` | Gate | No | `settings.py` | `.env` / `rule_overrides` |
| `EVENT_UNKNOWN_POLICY` | `block` | Gate | No | `settings.py` | `.env` |
| `WEEKLY_LOSS_BRAKE` | `0.03` | Gate | No | `settings.py` | `.env` |
| `MIN_AVG_TRADED_VALUE_CR` | `5.0` | Gate | No | `settings.py` | `.env` |
| `MAX_RESEARCH_CANDIDATES` | `8` | Discovery | No | `settings.py` | `.env` |
| `DAILY_LLM_BUDGET_USD` | `1.00` | LLM | No | `settings.py`, `supabase-data.ts` | `.env`, Vercel |
| `GEMINI_API_KEY` | `""` | LLM | **Yes** | `settings.py` | `.env`, Actions secret |
| `ANTHROPIC_API_KEY` | `""` | LLM | **Yes** | `settings.py` | `.env`, Actions secret |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | LLM | No | `settings.py` | `.env` |
| `OLLAMA_MODEL` | `llama3.2:3b` | LLM | No | `settings.py` | `.env` |
| `OLLAMA_READ_TIMEOUT` | `300` | LLM | No | `settings.py` | `.env` |
| `AGENT_MODEL_*` | `google/gemini-2.5-flash` | LLM | No | `settings.py` | `.env` |
| `AGENT_SCHEMA_RETRY_ENABLED` | `true` | LLM | No | `settings.py` | `.env` |
| `SLACK_WEBHOOK_URL` | `""` | Slack | **Yes** | `settings.py`, `dashboard/app/api/alerts/test/route.ts` | `.env`, Actions, Vercel |
| `SLACK_ALERTS_ENABLED` | `false` | Slack | No | `settings.py` | `.env`, Actions |
| `DASHBOARD_BASE_URL` | `http://localhost:3000` | Slack | No | `settings.py` | `.env`, Actions |
| `DATABASE_URL` | `postgresql://...` | Infra | **Yes** | `settings.py`, `dashboard/lib/db.ts` | `.env`, Actions, Vercel |
| `BETTER_AUTH_SECRET` | `""` | Auth | **Yes** | `dashboard/lib/server-auth.ts` | Vercel, `dashboard/.env.local` |
| `BETTER_AUTH_URL` | `http://localhost:3000` | Auth | No | `dashboard/lib/auth.ts` | Vercel, `dashboard/.env.local` |
| `CRON_SECRET` | `""` | Infra | **Yes** | `dashboard/app/api/cron/watchdog/route.ts`, `trigger/route.ts` | Vercel |
| `GITHUB_DISPATCH_TOKEN` | `""` | Infra | **Yes** | `dashboard/app/api/cron/trigger/route.ts` | Vercel (optional) |
| `API_KEY` | `changeme-local-dev` | Infra | **Yes** | `settings.py` | `.env` |
| `ENVIRONMENT` | `development` | Infra | No | `settings.py`, `supabase-data.ts` | `.env`, Actions, Vercel |
| `LOG_LEVEL`, `LOG_FILE` | `INFO`, `logs/trader.log` | Infra | No | `settings.py`, `daily_run.py` | `.env` |
| `TRADE_DATE` | today IST | Runtime | No | `daily_run.py`, `pre_market.py` | CLI / backfill |
| `BHAVCOPY_ENABLED` | `true` | Discovery | No | `settings.py`, `runtime.py` | `.env`, Actions |
| `BHAVCOPY_LOOKBACK_DAYS` | `300` | Discovery | No | `settings.py`, `runtime.py` | `.env`, Actions |
| `BHAVCOPY_POLL_ATTEMPTS` | `1` | Discovery | No | `settings.py`, `runtime.py` | `.env`, Actions |
| `BHAVCOPY_POLL_INTERVAL_SECONDS` | `0.0` | Discovery | No | `settings.py`, `runtime.py` | `.env`, Actions |
| `SCREEN_MODE` | `legacy` | Discovery | No | `settings.py`, `runner.py` | `.env`, Actions var |
| `EOD_STORE_BACKEND` | `postgres` | Discovery | No | `settings.py`, `runner.py`, `replay_screen.py` | `.env`, Actions var |
| `EOD_ARCHIVE_LOCAL_PATH` | `data/eod_bars.parquet` | Discovery | No | `settings.py`, `runner.py`, `archive_cli.py`, `replay_screen.py` | `.env` |
| `EOD_ARCHIVE_MAX_SESSIONS` | `520` | Discovery | No | `settings.py`, `runner.py`, `archive_cli.py` | `.env`, Actions |
| `EOD_ARCHIVE_REPO` | `""` (`GITHUB_REPOSITORY`) | Discovery | No | `settings.py`, `parquet_archive.py` | `.env`, Actions |
| `EOD_ARCHIVE_RELEASE_TAG` | `eod-archive` | Discovery | No | `settings.py`, `parquet_archive.py` | `.env`, Actions |
| `EOD_ARCHIVE_ASSET_NAME` | `eod_bars.parquet` | Discovery | No | `settings.py`, `parquet_archive.py` | `.env`, Actions |
| `EOD_ARCHIVE_TOKEN` | `""` (`GITHUB_TOKEN`) | Discovery | **Yes** | `settings.py`, `parquet_archive.py` | `.env`, Actions secret |
| `WEEKLY_REVIEW_LLM_NARRATIVE` | `false` | Weekly Review | No | `settings.py`, `weekly_review.py`, `review/renderer.py` | `.env`, Actions |
| `WEEKLY_REVIEW_NARRATIVE_MODEL` | `google/gemini-2.5-flash` | Weekly Review | No | `settings.py`, `weekly_review.py`, `review/renderer.py` | `.env`, Actions |
| `WEEK_END` | today IST | Runtime | No | `weekly_review.py` | CLI / backfill |

## Canonical Schedule (IST)
- **Pre-market digest**: `08:23` Mon–Fri
- **Post-close pipeline**: `18:15` Mon–Fri
- **Watchdog**: `19:37` Mon–Fri
- **Weekly review**: `10:13` Sat (`43 4 * * 6` UTC in `.github/workflows/weekly_review.yml`, `13 10 * * 6` in `dashboard/vercel.json`)

## Where in code
- [settings.py](file:///Users/macbookair/Documents/projects/quants/trader/config/settings.py)
- [.env.example](file:///Users/macbookair/Documents/projects/quants/.env.example)
