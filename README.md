# NSE LLM Trader

A personal, paper-trading multi-agent system for Indian equities (NSE).  
Five LLM agents debate 15 large-cap Nifty 50 stocks every weekday at 16:30 IST (via GitHub Actions) and produce structured trade decisions. All fills are **simulated** — no real money is ever touched in Phase 1.

> **Paper Trading Mode only.** `PAPER_TRADING_MODE=true` is enforced at the top of `daily_run.py`.

---

## How it works

```
16:30 IST (Mon–Fri, GitHub Actions)
         │
         ▼
  ┌─────────────────┐
  │  Data Ingestion  │  OHLCV · 18 RSS feeds · FII/DII flows
  └────────┬────────┘
           │  (per ticker, sequential)
           ▼
  ┌─────────────────┐
  │  News Sentiment  │  Gemini 2.5 Flash — sentiment score 0–1
  ├─────────────────┤
  │   Technical      │  Gemini 2.5 Flash — RSI, MACD, ADX, ATR …
  ├─────────────────┤
  │  Fundamentals    │  Gemini 2.5 Flash — valuation, FII flows, macro
  ├─────────────────┤
  │  Bull vs Bear    │  Gemini 2.5 Flash — adversarial 3-point debate
  ├─────────────────┤
  │ Portfolio Manager│  Gemini 2.5 Flash (→ escalation model if confidence < 0.5)
  └────────┬────────┘
           │
           ▼
  ┌─────────────────┐
  │  Paper Ledger   │  Simulated fill · cost model · circuit breakers
  └────────┬────────┘
           │
           ▼
  Supabase Postgres → Next.js dashboard (Vercel)
```

The full visual breakdown is available at `/how-it-works` in the dashboard.

---

## Stock universe

15 large-cap Nifty 50 stocks across 7 sectors:

| Symbol | Company | Sector |
|--------|---------|--------|
| RELIANCE | Reliance Industries | Energy |
| TCS | Tata Consultancy Services | IT |
| INFY | Infosys | IT |
| HDFCBANK | HDFC Bank | Banking |
| ICICIBANK | ICICI Bank | Banking |
| AXISBANK | Axis Bank | Banking |
| KOTAKBANK | Kotak Mahindra Bank | Banking |
| BAJFINANCE | Bajaj Finance | NBFC |
| HINDUNILVR | Hindustan Unilever | FMCG |
| ITC | ITC Limited | FMCG |
| LT | Larsen & Toubro | Capital Goods |
| BHARTIARTL | Bharti Airtel | Telecom |
| MARUTI | Maruti Suzuki | Auto |
| ASIANPAINT | Asian Paints | Paints |
| ADANIENT | Adani Enterprises | Conglomerate |

---

## Project structure

```
agentic-trading/
├── trader/                   # Python backend
│   ├── daily_run.py          # Post-close entry point — runs all 15 tickers sequentially
│   ├── pre_market.py         # Pre-market digest entry point (stub)
│   ├── weekly_review.py      # Weekly review entry point (stub)
│   ├── smoke_data.py         # Data source reachability smoke test
│   ├── agents/               # 5 LLM agents (base, news_sentiment, technical,
│   │                         #   fundamentals, bull_bear, portfolio_manager)
│   ├── ingestion/            # market_data, news (18 RSS feeds), fii_dii, dedup
│   ├── orchestration/        # LangGraph state machine (graph, state, runner)
│   ├── ledger/               # paper_trade, cost_model, circuit_breaker
│   ├── storage/              # Supabase PostgreSQL helpers + report builder
│   ├── metrics/              # Sharpe, Sortino, drawdown, benchmarks
│   ├── api/                  # Optional/legacy FastAPI routes (not used by dashboard)
│   ├── prompts/              # Agent prompts as versioned Markdown files
│   ├── config/               # Pydantic settings + ticker list
│   └── tests/                # pytest suite
├── dashboard/                # Next.js 14 App Router (Vercel, reads Supabase directly)
│   ├── vercel.json           # Vercel Cron watchdog (/api/cron/watchdog at 18:00 IST)
│   └── app/
│       ├── page.tsx          # Main dashboard (NAV chart, positions)
│       ├── decisions/        # Agent decision log with date filter
│       ├── metrics/          # Performance vs 5 benchmarks
│       ├── logs/             # Daily run log viewer
│       ├── report/           # Daily run report viewer
│       └── how-it-works/     # Visual system architecture explainer
├── supabase/                 # Postgres schema & additive migrations
├── .github/workflows/        # Scheduled GitHub Actions (post_close, pre_market,
│                             #   weekly_review, smoke_data, backup)
├── legacy/infra/             # Unused legacy AWS Terraform/ECS config
└── pyproject.toml
```

---

## Prerequisites

- Python 3.12+ (`uv`)
- Node.js 18+
- Supabase PostgreSQL database (`DATABASE_URL`)

---

## Local setup

### 1. Clone and install

```bash
git clone <repo-url>
cd quants

# Python dependencies (Python 3.12, uses uv.lock)
uv sync --python 3.12 --frozen --extra dev

# Dashboard dependencies
cd dashboard && npm install && cd ..
```

### 2. Configure environment

```bash
# Python pipeline env (at repo root)
cp .env.example .env
# Edit .env — set DATABASE_URL and at minimum ANTHROPIC_API_KEY or GEMINI_API_KEY
# Leave KITE_* empty — Phase 2 only

# Next.js dashboard env (in dashboard/)
# Next.js reads dashboard/.env.local — set DATABASE_URL, BETTER_AUTH_SECRET, BETTER_AUTH_URL
cp .env.example dashboard/.env.local
```

Key variables:

| Variable | Where | Description |
|----------|-------|-------------|
| `DATABASE_URL` | Root + Dashboard | Supabase PostgreSQL connection string |
| `ANTHROPIC_API_KEY` | Root | Claude API key (Haiku/Sonnet agents) |
| `GEMINI_API_KEY` | Root | Gemini API key (Flash agents) |
| `BETTER_AUTH_SECRET` | Dashboard | Random 32+ char secret for Better Auth sessions |
| `BETTER_AUTH_URL` | Dashboard | Dashboard base URL (`http://localhost:3000` locally) |
| `SLACK_WEBHOOK_URL` | Root + Dashboard | Slack incoming webhook for failure & watchdog alerts |
| `CRON_SECRET` | Dashboard | Vercel Cron bearer token for `/api/cron/watchdog` |
| `PAPER_TRADING_MODE` | Root | Must be `true` in Phase 1 |
| `DRY_RUN` | Root | `true` = run pipeline but skip all database writes |
| `OLLAMA_BASE_URL` | Root | Local Ollama fallback when cloud API keys are absent |

If both `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` are empty, agents automatically fall back to Ollama (`OLLAMA_MODEL`, default `llama3.2:3b`).

### 3. Initialize Supabase schema (first time)

Run [supabase/schema.sql](supabase/schema.sql) and [supabase/migrations/002_precomputed_metrics.sql](supabase/migrations/002_precomputed_metrics.sql) in the Supabase SQL Editor (or via `psql "$DATABASE_URL"`).

### 4. Start the dashboard

```bash
cd dashboard
npm run dev
# → http://localhost:3000
```

The Next.js dashboard reads directly from Supabase Postgres server-side (`DATABASE_URL`). FastAPI (`trader/api`, `trader/main.py`) is optional/legacy and not required in the request path.

---

## Running the pipeline

### Smoke-test all data sources

```bash
uv run python -m trader.smoke_data
```

Checks `yfinance`, NSE/ET/Livemint/Business Standard RSS feeds, FII/DII flows, corporate actions, and NSE trading holidays.

### Manual daily run

```bash
# Dry-run (no DB writes, full agent execution)
DRY_RUN=true uv run python -m trader.daily_run

# Full paper-trade run (writes positions, decisions, trades, NAV, and precomputed metrics)
uv run python -m trader.daily_run
```

The pipeline is idempotent — running it twice on the same date is safe (the second run is a no-op).

---

## Tests

```bash
uv run pytest trader/tests/

# Individual suites
uv run pytest trader/tests/test_cost_model.py   # Must pass — financial arithmetic
uv run pytest trader/tests/test_agents.py       # Schema validation + circuit breakers
uv run pytest trader/tests/test_ledger.py       # Position limits + NAV calculation
uv run pytest trader/tests/test_ingestion.py    # News fetch + dedup
```

---

## Serverless deployment (GitHub Actions + Supabase + Vercel)

- **Pipeline schedules (GitHub Actions in `.github/workflows/`):**
  - `post_close.yml`: Mon–Fri 11:00 UTC (16:30 IST) — runs `python -m trader.daily_run`
  - `pre_market.yml`: Mon–Fri 03:00 UTC (08:30 IST) — runs `python -m trader.pre_market`
  - `weekly_review.yml`: Saturday 04:30 UTC (10:00 IST) — runs `python -m trader.weekly_review`
  - `smoke_data.yml`: Manual dispatch — checks reachability of yfinance, RSS feeds, FII/DII, NSE APIs
  - `backup.yml`: Sunday 05:00 UTC (+ manual dispatch) — dumps Supabase Postgres to a compressed workflow artifact (30-day retention)
- **Database:** Supabase Postgres (`supabase/schema.sql`, `supabase/migrations/002_precomputed_metrics.sql`).
- **Dashboard & Watchdog (Vercel):** Set the Vercel Root Directory to `dashboard/`, add `DATABASE_URL`, `BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`, `SLACK_WEBHOOK_URL`, and `CRON_SECRET` as Vercel environment variables. The app reads Supabase Postgres directly in Server Components and Route Handlers, and runs `/api/cron/watchdog` at 12:30 UTC (18:00 IST) Mon–Fri to alert Slack if a trading day's `post_close` run is missing.
- **GitHub Actions secrets:** `DATABASE_URL`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `SLACK_WEBHOOK_URL`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`.
- **Legacy:** `legacy/infra/` (Terraform/ECS) and `trader/api/` (FastAPI) are unused in the serverless setup.

---

## Transaction costs (India 2025–26, CNC delivery)

| Charge | Rate |
|--------|------|
| Brokerage | ₹0 (Zerodha free delivery) |
| STT | 0.1% buy + 0.1% sell |
| NSE txn charge | 0.00297% both sides |
| GST | 18% on (brokerage + txn + SEBI fee) |
| SEBI fee | ₹10/crore |
| Stamp duty | 0.015% on buy only |
| DP charges | ₹15.93 on sell only |
| **Round-trip total** | **~25.5–28 bps** |

The Portfolio Manager only places a BUY if the expected move exceeds the 28 bps cost hurdle.

---

## Circuit breakers

| Breaker | Trigger | Effect |
|---------|---------|--------|
| Portfolio Drawdown | ≥ 10% NAV | No new BUY — EXIT/HOLD only |
| LLM Cost | Daily spend > $1.00 | Alert + cheaper model substituted |
| Concentration | Any position ≥ 15% NAV | No further adds |
| Sector Cap | Any sector ≥ 40% NAV | No new entries in that sector |
| Restricted Ticker | Stock on NSE ASM/GSM/T2T | Force EXIT |
| Quiet Skip | No news 24 h AND price Δ < 1.5% | Skip pipeline entirely |

---

## Legacy AWS deployment

The previous AWS Terraform/ECS configuration has been archived to `legacy/infra/` and is no longer used.

---

## Phase roadmap

| Phase | Status | Description |
|-------|--------|-------------|
| **Phase 1** | Active | Paper trading — all decisions simulated, no real orders |
| **Phase 2** | Future | Live trading via Zerodha Kite API — unlocks after 30-day Phase 1 validation |

---

## Key constraints (never relax in Phase 1)

- `PAPER_TRADING_MODE=true` checked at the top of `daily_run.py` — exits if false
- `kiteconnect` order-placement methods (`place_order`, `modify_order`, `cancel_order`) must not exist in the codebase until Phase 2
- All datetimes must be timezone-aware IST (`Asia/Kolkata`)
- Never store full article body — headline + URL + 2-sentence summary only
- Secrets loaded from environment / GitHub Actions secrets / Vercel env vars only — `.env` is gitignored

---

*Personal experiment. Not financial advice.*
