> **Paper Trading Only (`PAPER_TRADING_MODE=true`) · CNC Delivery · NSE · Not Financial Advice**  
> LLMs propose research theses, adversarial debates, and 1–5 scorecards. Deterministic Python code owns every rupee, level, position size, 14-rule gate decision, next-open fill, stop/target exit, wallet entry, and Slack alert.

---

## Core Principles & Safety Rails

- **Code does money, LLMs propose**: Entry zones, stop-losses, Target 1 & 2, share counts, G1–G14 gate checks, next-open fills, exits, NAV, and alerts are deterministic Python. Language models never calculate prices, quantities, P&L, or execution decisions.
- **No same-day close fills**: Signals generated after market close are queued in `pending_orders` and filled at the **next session's open + 3 bps slippage**, subject to an open-gap check.
- **Delivery (`CNC`) only**: All trades model delivery equity holdings. Real broker APIs (Zerodha Kite) are never imported or called in v1.
- **Fail closed**: Missing reference market bars (`DATA_STALE`), shrunken Bhavcopy coverage (`< 492` Nifty 500 symbols), unreadable corporate event calendars (`G10`), or unreachable NSE ASM/GSM restriction lists (`G3`) block new entries automatically.
- **Profile first**: Holding horizon (`swing` / `positional` / `long_term`), risk per trade %, max open positions, paper capital, and the `Autopilot` master switch are persisted in Postgres (`profile`) and merged with whitelisted rule overrides (`config/rules.py`).

---

## Scheduled Jobs & Infrastructure

The system runs on a **serverless** stack — **Vercel** (Next.js 14 dashboard, read-only UI, and Vercel Cron triggers/watchdog), **GitHub Actions** (Python pipelines), **Supabase PostgreSQL** (all operational state, market bars, wallet ledger, and audit logs), and **Slack Incoming Webhooks** (alerts and digests). No DynamoDB, S3, Redis, or AWS ECS services are used.

| Job | Schedule (IST) | Trigger | Entry Point | Purpose |
| --- | --- | --- | --- | --- |
| **Pre-Market Digest** | `08:23` Mon–Fri | Vercel Cron & GitHub Actions | `python -m trader.pre_market` | Sends Slack digest of `QUEUED` orders & today's watchlist; makes no new decisions |
| **Post-Close Pipeline** | `18:15` Mon–Fri | Vercel Cron & GitHub Actions | `python -m trader.daily_run` | Polls NSE Bhavcopy, settles open fills, checks exits, marks NAV, researches candidates, queues orders |
| **Watchdog** | `19:37` Mon–Fri | Vercel Cron (`/api/cron/watchdog`) | Next.js API Route | Verifies today's post-close run completed on non-holidays; alerts if missed |
| **Weekly Review** | `10:13` Saturday | Vercel Cron & GitHub Actions | `python -m trader.weekly_review` | Computes closed-trade stats & R-multiples, writes advisory lessons & whitelisted rule proposals |

---

## Six-Layer Autopilot Architecture

| Layer | Execution | What It Does |
| --- | --- | --- |
| **1. Profile & Rules** | Deterministic Python | Loads saved investor profile (`profile`) merged with `settings.py` and approved `rule_overrides` (`config/rules.py`). |
| **2. Discover** | Deterministic Python | Syncs NSE full Bhavcopy (`bhavcopy_bars`) across the Nifty 500 universe (`nse500.csv`), scans 20D price breakouts, median-volume surges, delivery %, RSS results/order wins, and FII/DII flows into up to **8** daily candidates. |
| **3. Research** | LLM Agents (LangGraph) | Sequential per-candidate graph: Restriction & Quiet checks → `NewsSentimentAgent` → `TechnicalAgent` → `FundamentalsAgent` → `BullBearAgent` → `PortfolioManagerAgent` → `ScorecardAgent` → `CostGuard` → `PersistPostgres`. |
| **4. Levels & Sizing** | Deterministic Python | Computes entry zone (nearest support / breakout retest), ATR or swing-low stop, Target 1 & Target 2, net R:R after ~28 bps round-trip costs, and share quantity `floor(capital × risk% ÷ (entry_high − stop))`. |
| **5. Paper Engine & Gate** | Deterministic Python | Evaluates rules **G1–G14**, ranks survivors by score then net R:R, queues top picks into `pending_orders`, fills at next open (+3 bps), debits/credits `PaperWallet`, and enforces stop/target/time exits daily. |
| **6. Weekly Review** | Deterministic Python *(optional LLM narrative off by default)* | Saturday 10:13 IST diagnostic report: pipeline funnel, data-vs-strategy gate blockers, threshold sensitivity, counterfactual near-miss replays, agent behaviour, data health, market regime, NAV vs Nifty 50, evaluation clock, config diff, deduplicated lessons, and whitelisted rule proposals (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`) requiring manual approval on `/review`. |

---

## Daily Post-Close Flow (`Steps 0–6`)

1. **Step 0 — Preflight & Catch-Up (`preflight.py`)**  
   Enforces `PAPER_TRADING_MODE=true`, skips NSE exchange holidays (`is_nse_holiday`, bypassed when `IS_MOCK=true`), and exits cleanly as a no-op if the date is already completed (`daily_run_already_completed`). Polls and syncs NSE full Bhavcopy (`BHAVCOPY_POLL_ATTEMPTS=4`, `180s` interval in prod; single-day `yfinance` fallback if Bhavcopy is blocked). Aborts with `DATA_STALE` if reference bars or universe coverage (`>= 492` Nifty 500 symbols) are missing. Automatically catches up up to 5 missed trading days using **Steps 0–3 only** before running today's full cycle.

2. **Step 1 — Settle Queued Orders (`settle_orders.py`)**  
   Fetches every prior-day `QUEUED` row in `pending_orders` and checks today's raw session **open** (`fill_pending_order`):
   - Cancels as `EXPIRED · gap above zone` if `open > entry_high × 1.015`.
   - Cancels as `EXPIRED · opened below stop` if `open <= stop`.
   - Leaves queued for one session if no bar exists, then expires as `EXPIRED · no data`.
   - Otherwise fills at `open × 1.0003` (+3 bps slippage), debits cash + regulatory delivery charges from `PaperWallet` (recording a `wallet_transactions` row), opens the CNC position, and emits `FILL_BUY`. Guarded SQL updates (`WHERE status = 'QUEUED'`) prevent duplicate fills on reruns.

3. **Step 2 — Deterministic Exits (`exits_step.py`)**  
   Evaluates every open position chronologically across unreviewed raw daily bars (`evaluate_exit_bars` + `execute_exit`):
   - **ASM / GSM / T2T Restricted**: forces exit when exchange surveillance status becomes `RESTRICTED`.
   - **Gap-Down Stop**: if `open <= stop_loss_price`, exits at `open` (`STOP_HIT`, marked gapped).
   - **Intraday Stop**: else if `low <= stop_loss_price`, exits at `stop_loss_price` (`STOP_HIT`).
   - **Target 1**: else if `high >= target_price`, performs a full exit at `target_price` (`TARGET_HIT`). *Stop checks run before Target 1 so stops always win same-bar ties; Target 2 is informational.*
   - **Horizon Time Exit**: if `days_held >= horizon_days`, exits at session `close` (`TIME_EXIT`).
   - Credits net proceeds back to `PaperWallet`, logs `STOP_HIT` / `TARGET_HIT` / `TIME_EXIT` alerts, and records stop-out dates for the 3-day G12 cooldown.

4. **Step 3 — Mark to Market & Risk Brakes (`mark.py`)**  
   Values open holdings at today's raw close, computes portfolio NAV, cash balance, and drawdown vs peak, evaluates circuit breakers (10% drawdown, 15% single-stock concentration, 40% sector cap, daily LLM budget) plus the 3% weekly loss brake (`WEEKLY_LOSS_BRAKE`), and upserts `nav_history` alongside Nifty 50 close and daily return.

5. **Step 4 — Discover & Research (`research.py`, `graph.py`)**  
   Runs `scan_candidates` over backward-chained split-adjusted Bhavcopy bars (using volume vs median of prior 20 non-zero sessions, 20D high breakouts, and delivery %) plus news catalysts and FII/DII flows. Processes up to `MAX_RESEARCH_CANDIDATES` (default `8`) sequentially through the LangGraph pipeline while `daily_cost_usd < DAILY_LLM_BUDGET_USD`:
   - `NewsSentimentAgent`: scores 24h RSS news polarity (`0–1`), events, and confidence.
   - `TechnicalAgent`: evaluates RSI-14, SMA 5/20/50, EMA 12/26, MACD, Bollinger Bands, ATR, ADX, VWAP, and volume ratio.
   - `FundamentalsAgent`: evaluates P/E, P/B, RoE, D/E, revenue growth, FII/DII net ₹ crore flows, and macro tailwinds.
   - `BullBearAgent`: structured 3-point adversarial bull vs bear debate using the three analyst outputs.
   - `PortfolioManagerAgent`: runs **3-sample majority voting** and escalates to `AGENT_MODEL_PORTFOLIO_MANAGER_ESCALATION` if confidence `< 0.50`. Outputs structured thesis & directional proposal (never sizes final quantity or fills).
   - `ScorecardAgent`: scores 6 dimensions (`1–5` each), sourced thesis bullets (`<= 3`), risks, and thesis invalidation conditions. Deterministic code computes `weighted_total` (`Business Quality 20%`, `Growth 20%`, `Balance Sheet 15%`, `Valuation 20%`, `Technical Setup 15%`, `Catalyst & Context 10%`) and label (`>= 4.0 Strong interest`, `3.0–3.99 Watchlist`, `< 3.0 Avoid for now`).

6. **Step 5 — Levels, Gate & Queue (`decide.py`)**  
   For BUY proposals, runs `compute_levels_and_size` and `evaluate_autopilot_gate` (`G1`–`G14`), saving a full 14-rule `gate_results` audit row for every candidate (passed or skipped). Top-ranked passing trades (max `2` entries/day, `1` per sector) are inserted into `pending_orders` as `QUEUED` for tomorrow's open.

7. **Step 6 — Publish & Digest (`publish.py`)**  
   Persists `research_reports`, `watchlist_entries`, `daily_reports`, and precomputed `portfolio_metrics`, then sends `DIGEST_POST_CLOSE` to Slack (rolling up whenever > 8 alerts fire in a single run) before marking the run date complete.

---

## Autopilot Entry Gate (`G1`–`G14`)

Evaluated deterministically in `trader/autopilot/gate.py`. PM confidence is logged for visibility only and is **never** a gate input.

| ID | Rule | Default / Limit | Fail / Block Behaviour |
| --- | --- | --- | --- |
| `G1` | Autopilot enabled & paper mode active | `AUTOPILOT_ENABLED=true`, `PAPER_TRADING_MODE=true` | Skip all entries |
| `G2` | No buy-blocking circuit breaker active | Drawdown `< 10%`, single position `< 15%`, sector `< 40%` | Skip, emit `CIRCUIT_BREAKER` once |
| `G3` | Clean surveillance status & liquidity | Not on ASM/GSM/T2T; `BE` series blocked; 20D avg traded value `>= ₹5 Cr` | Fail closed on `RESTRICTED` or `UNKNOWN` |
| `G4` | Risk-rule sizing & cost sanity | `qty >= 1`, position `<= 10%` NAV autopilot cap (`<= 15%` hard cap), cost `<= 1%` | Resize down to cap; skip if `< 1` share |
| `G5` | Open slot & cash availability | Open positions `< max_positions`; `PaperWallet` covers value + delivery charges | Skip |
| `G6` | Net Reward-to-Risk to Target 1 | `net_rr >= 2.0` after ~28 bps delivery costs + slippage | Skip |
| `G7` | Stop distance valid for horizon | Swing `<= 8%`, Positional `<= 15%`, Long term `<= 25%` | Skip |
| `G8` | Scorecard quality threshold | `weighted_total >= 3.5` | Skip |
| `G9` | Multi-agent agreement | `3/3` PM samples `BUY`, `>= 2/3` analysts supportive, debate winner `!= BEAR` | Skip |
| `G10` | Corporate event blackout window | No results, ex-date, or board meeting within `horizon + 2` days | Fail closed if calendar unreadable (`block`) |
| `G11` | Fresh bar & no circuit lock | Latest bar matches `trade_date`; stock not locked at upper/lower limit | Skip |
| `G12` | Order cadence & cooldowns | Max `2` new entries/day, `1` per sector, no re-entry within `3` trading days of stop-out | Skip |
| `G13` | Weekly loss brake | Current week return `> -3.0%` of NAV | Pause entries until Monday; emit `WEEKLY_LOSS_BRAKE` |
| `G14` | Daily LLM budget available | Spend `< DAILY_LLM_BUDGET_USD` (`$1.00`/day default) | Stop researching remaining candidates |

---

## Data Sources, Prompt Caching & Reliability

- **Bhavcopy & Market Data (`bhavcopy.py`, `nse/`, `market_data.py`)**: Primary OHLCV comes from official NSE full Bhavcopy (`sec_bhavdata_full_{ddmmyyyy}.csv`) fetched via the custom resilient `NSEClient` (cookie warm-up, browser headers, timeouts, retries — `nselib` is not used). Both `EQ` and `BE` series are stored under `(trade_date, symbol, series)` in `bhavcopy_bars`. Steps 1–3 always use raw unadjusted prices (adjusting open positions/queued orders directly on corporate ex-dates); Step 4 indicators chain backward `PREV_CLOSE_t / close_{t-1}` split/bonus factors when variance exceeds 3%. `yfinance` serves as a single-day fallback and provides fundamental ratios.
- **18 RSS Feeds & Deduplication (`news.py`, `dedup.py`)**: Fetches **NSE Official** (6 feeds: Financial Results, Board Meetings, Corporate Actions, Announcements, Insider Trading, Shareholding Pattern), **Economic Times** (6 feeds), **Livemint** (2 feeds), and **Business Standard** (4 feeds). Titles, URLs, and short summaries only (never full article bodies) are deduplicated via `rapidfuzz` `token_set_ratio` at an `85%` similarity threshold (Jaccard word-set fallback) and cached in-memory (`trader/ingestion/cache.py`).
- **Prompt Caching & Validation (`agents/base.py`)**: Shared instructions in `prompts/system_shared.md` are sent with Anthropic `cache_control: ephemeral` on Anthropic models. Every LLM response is validated with Pydantic models and retried once on schema failure before falling back to safe defaults (`HOLD` / `scorecard_fallback`).

---

## Indian Equity Transaction Cost Model (`cost_model.py`)

All monetary calculations use `Decimal` precision (`cost_model.py` and `PaperWallet`) based on Zerodha's published NSE equity schedule:

| Component | Delivery (`CNC` — Active) | Intraday (`MIS` — Reference) |
| --- | --- | --- |
| **Brokerage** | `₹0` (free delivery) | `min(₹20, 0.03%)` per order |
| **STT** | `0.1%` on BUY & SELL | `0.025%` on SELL only |
| **NSE Transaction Charge** | `0.00297%` both sides | `0.00297%` both sides |
| **SEBI Turnover Fee** | `₹10 / crore` (`0.0001%`) | `₹10 / crore` (`0.0001%`) |
| **GST** | `18%` on brokerage + txn + SEBI | `18%` on brokerage + txn + SEBI |
| **Stamp Duty** | `0.015%` on BUY only | `0.003%` on BUY only |
| **DP Charge** | `₹15.93` per scrip on SELL only | `₹0` |
| **Slippage Buffer** | `3 bps` per leg | `3 bps` per leg |
| **Round-Trip Benchmark** | **~25.5–28 bps** (regulatory) | **~10.6–13 bps** (regulatory) |

---

## Wallet Architecture & Phase Roadmap

- **Wallet Isolation (`trader/wallet/`)**: `PaperWallet` simulates real-world cash debits, credits, paise-level rounding, and insufficient-balance guards while persisting every cash movement to `wallet_transactions` keyed by `instance_id`. `BrokerWallet` reserves the exact same interface for future live execution.
- **Phase 1 — Autopilot Paper Trading (Active)**: Dynamic Nifty 500 Bhavcopy discovery, 6-agent LangGraph research, 14-rule gate, `PaperWallet`, Postgres persistence, Slack alerts, weekly learning review, and optional `IS_MOCK=true` end-to-end simulation mode.
- **Phase 2 — Live Execution (Future)**: Zerodha Kite API CNC order execution routed behind `BrokerWallet` once multi-month paper performance and risk stability are validated.
