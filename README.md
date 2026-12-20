# Quants — Autopilot Paper Trader (NSE/BSE)

A personal, **paper-only** stock research and autopilot trading system for Indian equities (`CNC` delivery). Every weekday after market close, it scans liquid NSE stocks, runs AI-assisted research and a weighted scorecard, validates trades through a deterministic **14-rule Autopilot Gate**, queues passing orders for the next session's open, enforces stops/targets from daily high/low bars, and sends Slack alerts.

> **Paper Trading Mode only.** `PAPER_TRADING_MODE=true` is enforced at every entry point (`daily_run.py`, `pre_market.py`, `weekly_review.py`). Real money is never touched and broker order APIs are never imported or called.

---

## How It Works

The system runs on a three-job serverless schedule (GitHub Actions + Supabase Postgres + Vercel):

| Job | Schedule (IST) | Entry Point | Purpose |
| --- | --- | --- | --- |
| **Post-Close Pipeline** | 18:15 Mon–Fri (`45 12 * * 1-5` UTC) | `python -m trader.daily_run` | Settles yesterday's queued orders at today's open, checks exits, marks NAV, scans & researches tomorrow's candidates |
| **Pre-Market Digest** | 08:23 Mon–Fri (`53 2 * * 1-5` UTC) | `python -m trader.pre_market` | Sends Slack summary of queued orders & today's watchlist (makes no trading decisions) |
| **Weekly Review** | 10:13 Sat (`43 4 * * 6` UTC) | `python -m trader.weekly_review` | Computes closed-trade stats vs Nifty 50, writes advisory lessons, and proposes whitelisted rule tweaks |
| **Watchdog** | 18:00 Mon–Fri (`30 12 * * 1-5` UTC) | Vercel Cron `/api/cron/watchdog` | Alerts Slack if a trading day's post-close run is missing |

### Inside the 18:15 IST Post-Close Run (Steps 0–6)

**Only Step 4 uses language models.** Everything involving money, prices, sizing, fills, exits, gate rules, wallet balances, and alerts is deterministic Python.

```
Step 0 · Preflight      Enforce PAPER_TRADING_MODE, skip NSE holidays, load profile & wallet,
                        and fail closed (DATA_STALE) if today's reference bar is missing.
Step 1 · Settle Orders  Fill yesterday's QUEUED orders at today's open + 3 bps slippage + CNC costs.
                        Cancel orders that gap >1.5% above the entry zone or open below stop.
Step 2 · Exits          Check open positions against today's high/low:
                        gap-down stop → intraday stop (wins ties) → Target 1 → horizon time exit.
Step 3 · Mark & Brakes  Update NAV from holdings' close prices; check 10% drawdown, 15% single-name,
                        40% sector breakers, and the 3% weekly loss brake.
Step 4 · Research (LLM) Scan NSE 500 candidates (up to MAX_RESEARCH_CANDIDATES=8) and run the
                        6-agent LangGraph pipeline (News, Technical, Fundamentals, Bull/Bear,
                        Scorecard, Portfolio Manager).
Step 5 · Levels & Gate  Compute entry zone, ATR/swing stop, Target 1/2, net R:R, and risk-rule size.
                        Evaluate all 14 gate rules (G1–G14) and queue top survivors for next open.
Step 6 · Publish        Save watchlist, research reports, gate results, metrics, daily report,
                        and send batched Slack alerts + DIGEST_POST_CLOSE.
```

> **Next-open execution:** Decisions are made on today's final data and queued for **tomorrow's open**. A stock on today's watchlist is a candidate for the next trading session, never a trade filled at the close that was just analysed.

---

## Key Features

- **Investor Profile First (`/profile`)**: Set your holding horizon (`Swing` ≤ 15d, `Positional` ≤ 126d, `Long term`), risk per trade (`0.5%`, `1%`, `2%`), max open positions (`3`, `5`, `8`), paper capital, and one-click `AUTOPILOT` toggle.
- **Dynamic Watchlist (`/watchlist`) & Deep Dive (`/stock/[symbol]`)**: Scans liquid NSE 500 constituents ([nse500.csv](trader/config/nse500.csv)) for volume/price breakouts and institutional tailwinds. Each deep dive shows sourced thesis bullets, the 6-bar weighted scorecard, deterministic levels/sizing, and the full 14-rule Gate Checklist.
- **Persistent Wallet (`trader/wallet/`)**: `PaperWallet` handles balance checks, paise-level rounding, and `DEBIT`/`CREDIT` transactions persisted to Postgres (`wallet_transactions`) and displayed in the **Wallet Ledger** on the Portfolio (`/`) page. Designed around a clean `Wallet` interface so a future live `BrokerWallet` plugs in without changing ledger logic.
- **Isolated `MockRuntime` (`IS_MOCK=true`)**: Complete offline end-to-end mode ([trader/mock/](trader/mock/)) with deterministic market bars and mock LLM responses, plus a `MOCK DATA` banner in the dashboard.
- **Multi-Instance Isolation (`INSTANCE_ID`)**: Every table and query is scoped by `INSTANCE_ID` (default `main`), letting you run isolated instances (e.g. `mock` or `rules_baseline`) in the same database.
- **Weekly Learning Loop (`/review`)**: Tracks sample progress toward 50 closed trades, computes hit rate and average R vs Nifty 50, writes advisory lessons, and submits whitelisted rule proposals (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`) that require explicit human approval.

---

## Project Structure

```
quants/
├── trader/
│   ├── daily_run.py              # Post-close entry point (16:30 IST)
│   ├── pre_market.py             # Pre-market Slack digest (08:30 IST)
│   ├── weekly_review.py          # Weekly review job (Sat 10:00 IST)
│   ├── smoke_data.py             # Data source reachability smoke test
│   ├── agents/                   # 6 LLM agents (news, technical, fundamentals, bull_bear, scorecard, pm)
│   ├── alerts/                   # Deterministic Slack Block Kit formatter, dedupe, roll-up
│   ├── autopilot/                # 14-rule gate (G1–G14) & slot/sector ranking
│   ├── config/                   # Pydantic settings, EffectiveRules, nse500.csv
│   ├── discovery/                # Universe metadata, breakout scanner, holiday & event calendars
│   ├── ingestion/                # yfinance OHLCV, RSS news, FII/DII flows, corporate actions, ASM/GSM restrictions
│   ├── ledger/                   # PaperTradingLedger, deterministic exits, CNC cost model, circuit breakers
│   ├── levels/                   # Deterministic entry zone, ATR/swing stop, Target 1/2, sizing
│   ├── metrics/                  # Sharpe, Sortino, drawdown, benchmarks
│   ├── mock/                     # Isolated MockRuntime & deterministic fixtures (IS_MOCK=true)
│   ├── orchestration/            # runner.py, runtime.py, research graph.py, modular steps/ (Steps 0–6)
│   ├── prompts/                  # Versioned Markdown agent prompts
│   ├── review/                   # Weekly closed-trade stats & whitelisted rule proposals
│   ├── storage/                  # Supabase PostgreSQL persistence & report builder
│   ├── wallet/                   # Wallet interface, PaperWallet, BrokerWallet slot
│   └── tests/                    # Offline pytest suite (240 tests)
├── dashboard/                    # Next.js 14 App Router (@polaris-frame/ui + Tailwind v4)
│   ├── app/                      # Portfolio (/), Watchlist, Decisions, Review, Analytics, Logs, Report, System, Profile, Stock Deep Dive
│   └── lib/                      # Direct Postgres reader (supabase-data.ts), Better Auth, server-side write routes
├── supabase/
│   ├── schema.sql                # Full Postgres schema snapshot
│   └── migrations/               # Additive migrations (002, 003_autopilot_v1, 004_wallet)
├── docs/                         # Numbered documentation (start at docs/README.md)
└── .github/workflows/            # post_close.yml, pre_market.yml, weekly_review.yml, ci.yml, backup.yml
```

---

## Local Setup

### 1. Install dependencies

```bash
# Python 3.12+ with uv
uv sync --python 3.12 --frozen --extra dev

# Next.js dashboard
cd dashboard && npm install && cd ..
```

### 2. Configure environment

```bash
cp .env.example .env
cp dashboard/.env.example dashboard/.env.local
```

Set at minimum:
- `DATABASE_URL` in both `.env` and `dashboard/.env.local` (use Supabase's **Session Pooler** IPv4 URI if your network or GitHub Actions runner is IPv4-only).
- `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` in `.env` (or leave blank to fall back to local Ollama via `OLLAMA_BASE_URL` / `OLLAMA_MODEL`).
- `BETTER_AUTH_SECRET` and `BETTER_AUTH_URL=http://localhost:3000` in `dashboard/.env.local`.
- Optional: `SLACK_WEBHOOK_URL`, `SLACK_ALERTS_ENABLED=true`, `INSTANCE_ID=main`.

### 3. Apply database schema & migrations

Run these in order via `psql "$DATABASE_URL"` or the Supabase SQL Editor:
1. [supabase/schema.sql](supabase/schema.sql)
2. [supabase/migrations/002_precomputed_metrics.sql](supabase/migrations/002_precomputed_metrics.sql)
3. [supabase/migrations/003_autopilot_v1.sql](supabase/migrations/003_autopilot_v1.sql)
4. [supabase/migrations/004_wallet.sql](supabase/migrations/004_wallet.sql)

### 4. Run the pipeline & dashboard

```bash
# Option A: Full end-to-end mock run (no external market or LLM API calls)
IS_MOCK=true INSTANCE_ID=mock TRADE_DATE=2026-06-02 .venv/bin/python -m trader.daily_run

# Option B: Dry-run with live market/LLM data (no DB writes)
DRY_RUN=true .venv/bin/python -m trader.daily_run

# Option C: Live paper-trading post-close run (after 16:30 IST, or pass TRADE_DATE=YYYY-MM-DD)
.venv/bin/python -m trader.daily_run

# Start the dashboard (http://localhost:3000)
cd dashboard && npm run dev
```

*(If running against `INSTANCE_ID=mock`, pass `IS_MOCK=true NEXT_PUBLIC_IS_MOCK=true INSTANCE_ID=mock npm run dev` so the dashboard reads the `mock` instance and displays the `MOCK DATA` indicator.)*

---

## Tests

All Python tests run offline with no network, LLM API, or database required:

```bash
# Backend suite
.venv/bin/pytest -q

# Python linter
.venv/bin/ruff check .

# Dashboard type-check, lint, and production build
cd dashboard && npm run type-check && npm run lint && npm run build
```

---

## Documentation

Read [docs/README.md](docs/README.md) for the full numbered guide covering architecture, Steps 0–6, Gate rules `G1`–`G14`, data model, alerts, configuration, operations runbook, and [docs/MOCK_E2E_GUIDE.md](docs/MOCK_E2E_GUIDE.md).

---

*Personal paper-trading experiment. Not financial advice.*
