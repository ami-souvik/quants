> **Paper Trading Only (`PAPER_TRADING_MODE=true`) · Delivery Equities (`CNC`) · National Stock Exchange of India (`NSE`) · Not Financial Advice**  
> Think of this system as an automated, super-disciplined **practice stock-picking lab**. It reads real Indian stock market data every evening, uses a team of AI analysts to study promising companies, and then forces every idea through strict, unbreakable mathematical safety checks before making *simulated* ("paper") buy and sell decisions. **No real money is ever invested, and no real broker orders are ever placed.**

---

## 1. What Is This System? (The 30-Second Explanation)

If you have never invested in the stock market before, here is the simplest way to picture what Quants does:

- Imagine you have **₹10,00,000 (10 lakh rupees)** of **pretend practice money** ("paper capital") sitting in a virtual bank account.
- Every weekday evening after India's stock market closes, this system wakes up automatically.
- First, it checks the pretend stocks it already "owns" — if a stock reached its safety floor (**stop-loss**), reached its profit goal (**target**), or stayed too long, it sells it.
- Next, it scans Indian companies listed on the stock exchange to shortlist up to **8 interesting candidates**.
- Then, a **team of 6 specialized AI analysts** researches each shortlisted company (news, price charts, company health, pros-and-cons debate, portfolio manager vote, and a final 1–5 scorecard).
- Finally, **strict Python math** — *never* the AI — calculates exact buy prices, safety exits, profit goals, how many shares to buy, and runs a **14-point safety checklist**. Only trades that pass **every single rule** are queued to be "bought" the next morning when the market opens.
- Everything is saved to a database, shown on this dashboard, and summarized in Slack alerts so you can watch, learn, and audit every decision.

> **Why "Paper Trading"?** Just like flight simulators let pilots practice in real weather without risking a real airplane, paper trading lets us test investing rules against **real market prices, real fees, and real news** without risking a single rupee of real money.

---

## 2. Share Market Basics (No Prior Knowledge Needed)

You do not need any finance background to understand this dashboard. Here are the handful of everyday ideas used everywhere in this guide:

### Stocks, Exchanges & Indices
- **Stock / Share:** A tiny piece of ownership in a real company (like TCS, Reliance, or HDFC Bank). If the company becomes more valuable, each share usually becomes more expensive.
- **NSE (National Stock Exchange):** India's main marketplace where millions of buyers and sellers trade shares every weekday (roughly `09:15 AM` to `03:30 PM` IST, excluding weekends and official exchange holidays).
- **Series (`EQ` vs `BE` vs `SM`):** NSE tags every stock with a trading category:
  - **`EQ` (Normal Equity):** Regular, freely tradable company shares. This is the **only** series our deterministic screener allows.
  - **`BE` (Trade-to-Trade / T2T):** Stocks placed under stricter exchange watch where you must settle every trade in full and cannot do quick back-and-forth trading. Our gate **blocks new entries** in `BE` stocks.
  - **`SM` (SME):** Small and medium enterprise stocks, which tend to be much smaller and harder to buy/sell smoothly. Excluded from the full-EQ screen.
- **Nifty 50:** A scorecard tracking 50 of India's largest, most established companies. When people say "the Indian market went up 1% today," they usually mean the Nifty 50 went up 1%.
- **Nifty 500:** A broader basket of roughly the 500 largest companies listed on NSE (used by the legacy scanner and as our benchmark metadata CSV).
- **ETFs, Mutual Funds, REITs & InvITs:** These trade on the stock exchange like shares, but they are *baskets of assets* (gold, index funds, office buildings, highways) rather than single operating companies. Our full-EQ screen filters these out so we only evaluate actual company equities.

### Reading One Day of Price Data (a "Bar")
For every stock on every trading day, the exchange publishes one official summary file called the **Bhavcopy**. Each stock gets one row (often called a **daily bar** or **OHLCV**):
- **Open:** The price at the very start of the trading day (`09:15 AM`).
- **High:** The highest price anyone paid during that day.
- **Low:** The lowest price anyone paid during that day.
- **Close:** The price at the end of the day (`03:30 PM`).
- **Prev Close:** Yesterday's official closing price.
- **Volume:** Total number of shares bought and sold that day.
- **Traded Value (Turnover):** Roughly `price × volume` — how many rupees changed hands. High traded value means the stock is **liquid** (easy to buy or sell without moving the price against yourself).
- **Delivery % (`deliv_pct`):** Of all shares traded that day, what percentage were actually transferred into buyers' long-term Demat accounts (rather than flipped back and forth inside the same day). Higher delivery often signals genuine investor conviction.

### Common Chart & Trading Concepts
- **Moving Average (`SMA20`, `SMA50`):** The average closing price over the last 20 or 50 trading days. It smooths out daily zig-zags so you can see the underlying direction.
- **Uptrend:** Price is generally rising — specifically, our screener defines an uptrend as `close > SMA50` **and** `SMA20 > SMA50` (today's price and the 1-month average are both above the ~2.5-month average).
- **Breakout:** When a stock finally pushes above the highest price it reached over the previous 20 trading days, backed by unusually heavy trading volume (at least `1.5×` its normal volume). Think of it as breaking through a ceiling.
- **Pullback:** Even strong, rising stocks take short breathers. A pullback setup spots a stock already in an uptrend that temporarily dipped close to its `SMA20` or `SMA50` support line within the last 3 days and then bounced back above `SMA20`. Think of it as catching a strong runner after a brief pause rather than chasing a sprint.
- **Relative Strength (`RS`):** Compares how much a stock rose over the last 63 trading days (~3 months) versus the Nifty 50 market average. If `rs_pct = 80`, that stock beat 80% of all eligible stocks relative to the market.
- **Already Ran (`already_ran`):** A warning flag when a stock has *already* jumped more than `20%` in just 20 trading days. Buying after a huge vertical jump carries high "chase risk" (it may be ready to drop back).
- **ATR (Average True Range, `ATR14`):** How much a stock typically swings up and down in a single day, averaged over 14 trading days. A calm stock has a small ATR; a jumpy stock has a large ATR.
- **Support & Resistance:**
  - **Support (Floor):** A recent price area where buyers previously stepped in and stopped the stock from falling further ("swing low").
  - **Resistance (Ceiling):** A recent price area where sellers previously stepped in and pushed the stock back down ("swing high").

### Managing Risk on Every Trade
- **Entry Zone (`entry_low` to `entry_high`):** The fair price band where we are willing to buy tomorrow morning. If the stock jumps way above this overnight, we skip it instead of overpaying.
- **Stop-Loss (`stop_loss`):** A pre-set emergency exit price below our buy price. If the stock falls to this price, we sell automatically to keep a small loss from turning into a disaster.
- **Target (`target1`, `target2`):** Our pre-set profit-taking price. In our paper engine, hitting **Target 1** sells the full position automatically (`target2` is recorded for reference only).
- **Reward-to-Risk Ratio (`R:R`):** Compares how much you stand to **win** if the trade hits Target 1 versus how much you stand to **lose** if it hits the stop-loss.
  - Example: If you risk **₹100** to try to make **₹250**, your **gross R:R is 2.5**.
  - **Net R:R** subtracts realistic taxes, exchange charges, and slippage first — so we only take trades where the reward is *still* at least **2× the risk after fees** (`net_rr >= 2.0`).
- **R-Multiple:** A universal way to grade trade results regardless of rupee size. `-1.0R` means you lost 1× your planned risk (stop hit). `+2.2R` means you made 2.2× your planned risk.
- **Slippage:** In real markets, you rarely get the exact textbook price on screen — you usually pay a tiny fraction more when buying and receive a tiny fraction less when selling. We conservatively penalize every simulated fill by **3 basis points (`0.03%`) per side**.
- **Delivery (`CNC`) vs Intraday (`MIS`):** `CNC` ("Cash and Carry") means buying shares and holding them for days or weeks in your account. `MIS` means buying and selling inside the same single day. This system **only models `CNC` delivery trades**.
- **Corporate Actions (Splits & Bonuses):** Sometimes a company divides its shares (e.g., a 2-for-1 split turns 1 share worth ₹1,000 into 2 shares worth ₹500). Nothing actually crashed! Our system detects these jumps automatically so charts and profits are never distorted.
- **Surveillance Lists (`ASM`, `GSM`, `T2T`):** Watchlists published by NSE for stocks showing unusual volatility or regulatory concerns. Our gate **blocks new purchases** in any restricted stock — and if we can't reach NSE's list, we **fail closed** (block safely rather than guess).
- **Circuit Lock:** Exchanges cap how far a stock can move in a single day (e.g. ±5%, ±10%, ±20%). If a stock gets "locked" at that limit with no willing sellers or buyers, you can't trade it normally.

---

## 3. The Golden Rule: "AI Proposes, Strict Math Decides"

Large Language Models (LLMs like Gemini or Claude) are wonderful at reading messy news headlines, spotting company risks, summarizing financial context, and arguing both sides of a debate. **They are terrible at strict arithmetic and following rigid risk limits every single day.**

Because of that, this system draws a hard wall between **AI judgment** and **deterministic Python code**:

| What AI (LLMs) Is Allowed to Do | What Deterministic Python Code Owns (100%) |
| --- | --- |
| Read last ~72h news headlines (weighted by `age_hours`) & gauge sentiment | Downloading & validating official NSE price data |
| Interpret chart indicators & trends | Filtering eligible companies & detecting splits/bonuses |
| Review financial ratios & institutional flows | Calculating entry zone, stop-loss, Target 1 & Target 2 |
| Argue the bull (pro) and bear (con) cases | Calculating share quantity & rupee position size |
| Vote `BUY / HOLD / SELL / SKIP` (3 independent samples) | Evaluating all **14 safety gates (`G1`–`G14`)** |
| Assign 1–5 criteria scores with written reasons | Next-day opening fills, gap cancellations & slippage |
| *(Optional, off by default)* Write weekly review prose | Stop-loss, target, time & restriction exits |
| — | Fees, taxes, cash balance (`PaperWallet`), NAV & Slack alerts |

### Core Safety Rails
- **Paper mode hard-enforced:** `PAPER_TRADING_MODE=true` is checked at startup and in gate `G1`. Real broker APIs (e.g. Zerodha Kite) are never imported or called.
- **No time-travel / no same-day fills:** Decisions made after `03:30 PM` today can **never** buy at today's closing price (which already happened). They sit in `pending_orders` and attempt to fill at **tomorrow's opening price + 0.03% slippage**, only if tomorrow's open passes the gap rule.
- **Fail closed:** Whenever critical data is missing or unreachable — missing price bars (`DATA_STALE`), shrunken Bhavcopy coverage, unreachable NSE ASM/GSM restriction lists (`G3`), or unreadable corporate event calendars (`G10`) — the system **blocks new buying automatically**. It never guesses and never gambles on stale data.
- **AI confidence is never a gate input:** If the AI says "I am 99% confident," the gate completely ignores that number. Only structured checks (`3/3 BUY` votes, supportive analysts, scorecard total `>= 3.5`, and hard math) matter.
- **Never pad with weak stocks:** In `deterministic` screening mode, if fewer than 8 stocks pass every deterministic gate — even **zero** — only the real survivors go to AI research. Zero survivors means **$0 AI cost** that day.
- **Profile first:** Your holding horizon (`swing` / `positional` / `long_term`), risk per trade %, maximum open positions, paper capital, and the `Autopilot` on/off switch live in Postgres (`profile`) and govern every calculation.

---

## 4. The Big Picture

### End-to-End Flow

```text
  [NSE Official Archives]    [18 News RSS Feeds]    [NSE ASM/GSM & Calendar]
             |                        |                        |
             v                        |                        |
  Step 0: Preflight & Sync            |                        |
  (Paper check, holiday skip,         |                        |
   catch-up up to 5 missed days,      |                        |
   download daily Bhavcopy)           |                        |
             |                        |                        |
             v                        |                        |
  Steps 1-3: Manage Existing Money    |                        |
  - Fill yesterday's queued orders    |                        |
    at today's open (+3 bps) or       |                        |
    expire on gap / missing data      |                        |
  - Check open holdings for exits:    |                        |
    Restricted -> Gap Stop -> Stop    |                        |
    -> Target 1 -> Time Exit          |                        |
  - Mark portfolio to market (NAV),   |                        |
    check drawdown & weekly brake     |                        |
             |                        |                        |
             v                        v                        v
  Step 4: Discover Candidates  --->  AI Research Team (LangGraph, sequential)
  (0 to 8 stocks; legacy Nifty 500   1. News & Sentiment Agent
   OR full-EQ deterministic screen)  2. Technical Analysis Agent
                                     3. Fundamentals Agent
                                     4. Bull vs Bear Debate Agent
                                     5. Portfolio Manager (3-sample vote)
                                     6. Scorecard Agent (6 weighted criteria)
                                              |
                                              v
                                     Step 5: Strict Math & 14-Rule Gate
                                     - Compute Entry / Stop / T1 / T2 / Qty
                                     - Evaluate G1..G14 (fail closed)
                                     - Rank survivors (max 2/day, 1/sector)
                                     - Save to pending_orders (QUEUED)
                                              |
                                              v
                                     Step 6: Publish & Notify
                                     - Save reports, watchlist, run_funnel,
                                       portfolio_metrics to Supabase Postgres
                                     - Send Slack digest (DIGEST_POST_CLOSE)
```

### The Six-Layer Autopilot Architecture

| Layer | Who Runs It | Plain-English Job |
| --- | --- | --- |
| **1. Profile & Rules** | Deterministic Python | Loads your investor settings (`profile`), environment defaults (`settings.py`), and any human-approved rule tweaks (`rule_overrides`). |
| **2. Discover** | Deterministic Python | Finds up to **8** stocks worth studying — either via the legacy Nifty 500 breakout scanner or the new full-EQ deterministic screening pipeline (`SCREEN_MODE`). |
| **3. Research** | AI Agents (LangGraph) | Puts each candidate through 6 structured AI analysts (news, charts, fundamentals, bull-vs-bear debate, 3-vote PM, 1–5 scorecard) while enforcing the daily dollar budget. |
| **4. Levels & Sizing** | Deterministic Python | Turns each chart into exact rupee numbers: entry zone, stop-loss, Target 1 & Target 2, net R:R after fees, and exact share count based on your risk %. |
| **5. Paper Engine & Gate** | Deterministic Python | Checks rules `G1`–`G14`, queues winners for tomorrow's open, simulates realistic fills & exits, tracks every rupee in `PaperWallet`, and prevents double-fills. |
| **6. Weekly Review** | Deterministic Python *(optional AI summary off by default)* | Runs every Saturday morning to diagnose why the system made (or skipped) trades, measure performance vs Nifty 50, and suggest safe rule tweaks for **manual human approval**. |

---

## 5. Scheduled Jobs & Infrastructure

The entire system runs on a **serverless** cloud stack — meaning no dedicated servers stay turned on 24/7. Everything wakes up on schedule, does its job, saves results, and shuts down.

- **Vercel (Next.js 14):** Hosts this read-only dashboard, API routes, login authentication, and scheduled Cron triggers/watchdog.
- **GitHub Actions:** Runs the Python pipelines (`daily_run`, `pre_market`, `weekly_review`) cleanly in the cloud.
- **Supabase PostgreSQL:** Stores all permanent data — price history, open/closed positions, virtual cash ledger, AI outputs, 14-rule gate audits, funnel counts, alerts, and weekly reports.
- **Slack Incoming Webhooks:** Sends crisp alerts and daily/weekly digests directly to your phone.

| Job | Schedule (IST) | Trigger | Entry Point | What It Does |
| --- | --- | --- | --- | --- |
| **Pre-Market Digest** | `08:23` Mon–Fri | Vercel Cron & GitHub Actions | `python -m trader.pre_market` | Sends a morning Slack summary of orders queued for today's open and today's watchlist. Makes **no** new decisions. |
| **Post-Close Pipeline** | `18:15` Mon–Fri | Vercel Cron & GitHub Actions | `python -m trader.daily_run` | Syncs NSE Bhavcopy, settles open fills, executes exits, updates NAV, discovers & researches candidates, runs `G1`–`G14`, queues orders, sends post-close digest. |
| **Watchdog** | `19:37` Mon–Fri | Vercel Cron (`/api/cron/watchdog`) | Next.js API Route | Checks whether today's post-close run finished properly on a non-holiday. Sends an urgent alert if it was missed. |
| **Weekly Review** | `10:13` Saturday | Vercel Cron & GitHub Actions | `python -m trader.weekly_review` | Diagnoses the full week (funnel, blockers, near misses, agents, data health, regime, NAV vs Nifty 50) and posts proposals to `/review`. |

> **Holiday Handling:** On weekends and official NSE holidays, trading jobs quietly exit without sending noisy alerts (only urgent operational alerts like `RUN_FAILED`, `DATA_STALE`, or the Saturday `WEEKLY_REVIEW` are allowed on non-trading days). If NSE holds a special trading session (like Muhurat trading) and publishes a Bhavcopy file, the pipeline still recognizes and processes it.

---

## 6. How Stocks Are Found: The Three Screening Modes (`SCREEN_MODE`)

Before spending any time or AI budget, the system has to decide **which up to 8 stocks** deserve deep research. This is controlled by the environment flag `SCREEN_MODE`:

| Mode | What Goes to AI Research | Purpose |
| --- | --- | --- |
| **`legacy`** *(default)* | Nifty 500 breakout/volume-surge scan (+ news catalysts, or fallback seed list if quiet) | Original baseline behaviour. Zero change unless you opt in. |
| **`shadow`** | **Still uses `legacy` candidates** for AI research | Runs the new full-EQ deterministic screen silently beside legacy, logs what it *would* have picked, and saves rows to `screen_results` for side-by-side comparison. |
| **`deterministic`** | **Top 0–8 survivors** from the full-EQ deterministic screen | Replaces legacy discovery completely. Only stocks that pass every setup and deterministic gate reach AI research. Never padded; **0 survivors = $0 AI cost**. |

> **Safety Net:** If an unexpected error occurs inside the optional screen or logging code (for example, a transient lookup issue), the run logs a warning and falls back to legacy candidates instead of crashing — *except* for the deliberate universe-health halt in `deterministic` mode described below.

### How the Deterministic Full-EQ Screen Works (4 Stages)

Unlike the legacy Nifty 500 list (which looks at today's 500 winners and can miss smaller rising companies or introduce **survivorship bias**), the deterministic screen builds its universe strictly from **each trade date's own complete NSE Bhavcopy**.

#### Stage A — Full EQ History Store & Corporate-Action Adjustment (`eod_bars`)
- Every regular company share (`series == EQ`) is stored in a dedicated table **`eod_bars`** (`symbol`, `date`, `series`, `open`, `high`, `low`, `close`, `prev_close`, `volume`, `traded_value`, `delivery_pct`, `isin`).
- The daily job fetches today's full Bhavcopy and automatically fills any gap of up to **5 missed sessions**.
- A local backfill CLI (`python -m trader.data.backfill_bhavcopy --sessions 520`) can populate ~2 years (~1M rows) idempotently and resumable, skipping holidays and 404s. An alert fires if `eod_bars` grows past **~300 MB**.
- **Automatic Split/Bonus Protection:** Whenever a stock's stored previous close differs from NSE's incoming `prev_close` by **more than 2%**, the system:
  1. Records the event in **`corporate_action_events`** (`symbol`, `date`, `factor = bhavcopy_prev_close / stored_prev_close`).
  2. Back-adjusts all earlier stored prices for that symbol by `factor` (and volume by `1 / factor`, keeping rupee traded value unchanged).
  3. Places the symbol on a **5-session cooldown** so it cannot be picked right around chaotic split/bonus dates.

#### Stage B — Eligible Universe Filters (Strict, Zero Survivorship Bias)
Starting from **every** row in the trade date's Bhavcopy, each stock must pass all of the following (exclusion counts are logged per reason):
1. **`series == EQ` only** — drops `BE` (T2T), `SM` (SME), bonds, and other series.
2. **Company equities only** — excludes ETFs, mutual fund units, REITs, and InvITs. Uses NSE's listed-equity master (`EQUITY_L.csv`, keeping `INE*` ISIN prefixes and rejecting `INF*` / non-`INE`) when reachable; otherwise falls back to symbol/name heuristics.
3. **Not in 5-session corporate-action cooldown.**
4. **At least `120` trading sessions** of history up to and including the trade date (excludes brand-new IPOs with too little chart history).
5. **Minimum share price:** `close >= ₹50` (`MIN_PRICE`, avoids ultra-cheap penny stocks).
6. **Minimum liquidity (`G3` rule):** 20-day average traded value `>= rules.min_avg_traded_value_cr` (default **₹5 Cr/day** — read directly from `EffectiveRules`, never redefined).

**Universe Health Guard:** If the trade date's Bhavcopy is missing, or the eligible universe shrinks **below 70% of its 20-day median size** (a sign of a corrupted or incomplete exchange file), `deterministic` mode **halts candidate selection**, sends one deduplicated `UNIVERSE_DEGRADED` Slack alert, **still manages exits and NAV for open positions**, spends $0 on AI research, and ends cleanly.

#### Stage C — Vectorised Signal Detection (One Fast Pandas Pass)
Using **only bars on or before the trade date** (strictly zero lookahead into the future), the screener computes features for every eligible stock in a single pandas pass:
- **Trend:** `close > SMA50` and `SMA20 > SMA50`.
- **Relative Strength (`rs_pct`):** Stock's 63-session return minus Nifty 50's 63-session return, ranked as a `0–100` percentile across all eligible stocks on that day.
- **Breakout Setup:** Reuses the exact `scanner.py` 20-day breakout trigger (`close > prior 20-day high`) **and** `already_ran` check (`20-day return > 20%`). Requires: breakout trigger is true, `vol_ratio >= 1.5` (today's volume vs median of prior 20 non-zero sessions), and **not** `already_ran`.
- **Pullback Setup:** Trend is true, price touched within `1 × ATR14` of `SMA20` or `SMA50` in the last **3 sessions**, `close` is back **above `SMA20`**, and **`rs_pct >= 60`**.
- **Qualification:** A stock advances if **at least one** setup (`breakout` or `pullback`) is true. Every numeric feature value is recorded, not just pass/fail flags.

#### Stage D — Staged Deterministic Gates (Cheap Checks First)
To keep external API calls fast and minimal, checks run from cheapest (pure local math) to slowest (external lookups):
1. **Levels, `G6` & `G7`:** Calls the **live** `compute_levels_and_size` function (no reimplementation) and checks pure `G6` (`net_rr >= 2.0`) and `G7` (stop distance within horizon limit). Records `target_method`, `gross_rr`, `net_rr`, and `stop_pct`.
2. **Composite Ranking & Sector Cap:** Survivors passing `G6` and `G7` are ranked on a `0–1` composite score combining five normalized ingredients:
   - **Trend Strength (`25%`):** How cleanly price and `SMA20` sit above `SMA50`.
   - **Relative Strength `rs_pct` (`25%`):** 63-day outperformance percentile vs Nifty 50.
   - **Volume Ratio (`20%`):** Breakout/activity volume surge vs 20-day median.
   - **Delivery % (`15%`):** Buyer conviction (`40%` neutral fallback if unavailable).
   - **Net R:R Headroom (`15%`):** How far `net_rr` clears `min_rr`.
   - At most **3 stocks per sector** may advance past ranking.
3. **External-Data Gates (One by One, Stopping at 8):** Walks down the ranked list checking `G3` (ASM/GSM surveillance + liquidity), `G10` (corporate event window, respecting `EVENT_UNKNOWN_POLICY`), and `G11` (fresh data & not circuit-locked). **Stops immediately once 8 symbols pass.** If fewer than 8 pass, only those survivors advance.
4. **Audit Persistence:** Every symbol that reached at least the setup stage is saved to **`screen_results`** (`stage_reached`, `setups`, `features`, `levels`, `gate_results`, `rank`, `selected`, `reason`).

### Read-Only Historical Replay (`replay_screen.py`)
You can test how the exact same screening rules would have behaved over the past 1–2 years **with zero AI cost**:
- Runs `python -m trader.research.replay_screen --from YYYY-MM-DD --to YYYY-MM-DD`.
- Strictly slices bars so date `D` **never sees any bar after `D`**.
- Skips external `G10` (events) and ASM/GSM checks (because NSE does not provide free point-in-time historical event/surveillance archives) and clearly notes this in its output.
- Simulates every selected stock with the live entry & gap-expiry rule, stop-before-target intraday rule, **15-session max hold**, and live delivery cost model + 3 bps slippage.
- Writes a trade-by-trade CSV and prints signals/day, zero-signal days %, T1-before-stop rate, and average net R — split by setup, `target_method`, stop-size bucket, and **earlier period vs final 6-month hold-out**.

> **Important Configuration Principle:** Every screen parameter lives in one object (`trader/config/screen.py` — `ScreenConfig`) with documented starting defaults. Defaults are **never tuned backwards** to fit recent results.

---

## 7. Inside the AI Research Team (6 Specialized Analysts)

For each shortlisted candidate (up to 8 per day, processed one at a time while `daily_cost_usd < DAILY_LLM_BUDGET_USD`), the system runs a structured **LangGraph** research assembly line. Before calling any AI model, it checks restriction status and quiet guards.

1. **`NewsSentimentAgent` (The News Reader)**  
   Reads the last ~72 hours of deduplicated headlines for the company (from 18 Indian financial/exchange RSS feeds, with a Google News RSS fallback when primary feeds return no hits). Each article includes `age_hours` so fresh news weighs more than older items; if no headlines exist, it reports `NEUTRAL` / `LOW` (quiet news flow, rather than treating it as a broken feed).
2. **`TechnicalAgent` (The Chart Reader)**  
   Reviews price history and computed technical indicators (`RSI-14`, `SMA 5/20/50`, `EMA 12/26`, `MACD`, `Bollinger Bands`, `ATR`, `ADX`, `VWAP`, and volume ratio) to output a chart view (`BUY`, `HOLD`, `SELL`, `EXIT_LONG`), trend, momentum, and volume signal.
3. **`FundamentalsAgent` (The Financial Health Analyst)**  
   Looks at cached `yfinance` company ratios (`P/E`, `P/B`, `RoE`, debt-to-equity, revenue growth, plus insider holding as a promoter-holding proxy, tagged with `as_of_date` and `data_staleness_days`), **FII/DII flows** (whether big foreign and Indian institutions are net buying or selling), real sector/macro headlines (`fetch_sector_news` when ticker news is quiet), and macro context (RBI rate, USD/INR, Nifty 1D/5D moves). Outputs `BULLISH`, `NEUTRAL`, or `BEARISH`, valuation tag, and red flags.
4. **`BullBearAgent` (The Devil's Advocate Debate)**  
   Takes all three analyst reports and writes a structured **bull case** (up to 3 reasons to buy) vs **bear case** (up to 3 reasons *not* to buy), names a `debate_winner` (`BULL`, `BEAR`, or `DRAW`), and highlights the single biggest risk. This prevents groupthink.
5. **`PortfolioManagerAgent` (The Proposal Maker — 3-Vote Panel)**  
   Reads every analyst report, the stock's **current closing price and 1-day return**, and live portfolio state, then votes **3 separate times** (`pm_samples`) to measure consistency — like asking three judges independently instead of trusting one lucky roll of the dice. If confidence falls below `0.50`, it escalates to the configured escalation model (`AGENT_MODEL_PORTFOLIO_MANAGER_ESCALATION`). Gate `G9` requires **unanimous `3/3 BUY` votes**. *(Final share counts, levels, and fills are always owned by Python.)*
6. **`ScorecardAgent` (The Grader — 1 to 5 Stars)**  
   Scores the company from `1` (weak) to `5` (outstanding) on 6 criteria, attaches sourced thesis bullets (up to 3), risks, and "kill conditions" (events that would break the thesis). **Python code** — not the AI — calculates the weighted average:

| Criterion | Weight | What It Measures |
| --- | --- | --- |
| **Business Quality** | `20%` | Competitive moat, market position, consistency |
| **Growth** | `20%` | Sales/earnings trajectory and momentum |
| **Valuation** | `20%` | Whether the stock price looks reasonable vs value |
| **Balance Sheet** | `15%` | Debt levels, cash cushion, financial safety |
| **Technical Setup** | `15%` | Cleanliness of the chart entry and trend |
| **Catalyst & Context** | `10%` | News triggers, institutional flows, macro backdrop |

**Scorecard Labels:** `>= 4.0` = **Strong interest** · `3.0–3.99` = **Watchlist** · `< 3.0` = **Avoid for now**.  
To enter a trade, Gate `G8` requires **`weighted_total >= 3.5`**.

> **Built-In Reliability:** Every AI response must strictly match a Pydantic schema. If the AI replies with malformed data, the system **retries once**; if it still fails, it safely falls back to neutral defaults (`HOLD` / fallback scorecard) so a glitchy AI reply can never trigger a reckless trade. Shared system prompts also use **Anthropic ephemeral prompt caching** when running on Anthropic models to keep costs low.

---

## 8. How Prices, Stops, Targets & Share Quantities Are Calculated

All numbers come from `trader/levels/calculator.py` (`compute_levels_and_size`). Even if the AI suggests its own stop or target, Python **records the difference for research** and uses **its own deterministic math** as the only source of truth.

1. **Daily Swing Size (`ATR14`):** Averages the true daily high-to-low range (including overnight gaps) over the last 14 sessions.
2. **Find Recent Floors & Ceilings:** Scans the last 20 sessions for local lows (**supports**) and the last 40 sessions for local highs (**resistances**).
3. **Entry Zone (`entry_low` to `entry_high`):**
   - `entry_low` sits near the higher of `nearest_support` or `last_close - 0.5 × ATR14`.
   - `entry_high` sits near `last_close` (capped between `last_close` and `min(recent_10_high, last_close + 0.3 × ATR14)`).
4. **Stop-Loss (`stop_loss`):**
   - Computes an ATR-based stop (`last_close - 1.75 × ATR14`) and a swing-low stop (`nearest_support - 0.25 × ATR14`).
   - Respects your horizon's maximum stop distance (`swing`: **8%**, `positional`: **15%**, `long_term`: **25%**). Default method `swing_low_or_atr` chooses the tighter/safer candidate within that limit.
   - `stop_distance = entry_high - stop_loss`.
5. **Target 1 & Target 2:**
   - **Resistance method (`resistance`):** If the nearest prior 40-bar ceiling above `entry_high` is at least `1.5 × stop_distance` away, Target 1 is set right at that ceiling.
   - **Measured-move method (`measured_move`):** Otherwise, Target 1 is set at `entry_high + 2.1 × stop_distance`.
   - **Target 2** (informational only) sits at the next higher ceiling or `target1 + 0.5 × (target1 - entry_high)`.
6. **Gross vs Net Reward-to-Risk:**
   - `gross_rr = (target1 - entry_high) / stop_distance`.
   - Estimates per-share transaction cost (`~28 bps` round-trip regulatory + `3 bps` exit slippage on target) and computes:
     `net_rr = (gross_reward - cost_per_share) / (stop_distance + cost_per_share)`.
   - *Important mathematical nuance:* Under `swing` mode (max stop `8%`), a `measured_move` target (`2.1×` gross) caps out around `net_rr ≈ 1.98` after ~34 bps costs — just shy of `G6`'s `2.00` bar. That means in `swing` mode, trades only clear `G6` when a genuine `resistance` ceiling sits sufficiently above `entry_high` (roughly `>= 2.15R+`).
7. **Share Quantity (Risk-Based Position Sizing):**
   - First asks: *"If this trade hits the stop-loss, what is the maximum rupee loss allowed?"*  
     `risk_budget = capital_inr × risk_pct` (default: `₹10,00,000 × 1% = ₹10,000`).  
     `risk_qty = floor(risk_budget / stop_distance)`.
   - Next checks the position-size cap so one stock can never dominate the portfolio:  
     `cap_qty = floor((NAV × min(10% autopilot cap, 15% hard cap)) / entry_high)`.
   - Picks the **smaller** of `risk_qty` and `cap_qty` (never rounding up!).

---

## 9. The Daily Post-Close Pipeline (`Steps 0–6`)

Here is the exact sequence run every weekday at `18:15 IST`:

1. **Step 0 — Preflight & Catch-Up (`preflight.py`)**
   - Verifies `PAPER_TRADING_MODE=true`.
   - Skips NSE holidays and already-completed dates (making accidental reruns harmless).
   - Syncs NSE Bhavcopy (`BHAVCOPY_POLL_ATTEMPTS=4`, `180s` wait in production; single-day `yfinance` fallback if blocked). Aborts with `DATA_STALE` if reference bars or universe coverage (`>= 492` Nifty 500 symbols) are missing.
   - If up to **5 previous trading days** were missed, automatically catches them up using **Steps 0–3 only** (oldest first) before running today. Beyond 5 missed days, sends `RUN_FAILED`.
2. **Step 1 — Settle Queued Orders (`settle_orders.py`)**
   - Looks at every `QUEUED` order created on a *previous* day and checks today's raw **opening price**:
     - If `open > entry_high × 1.015` → **cancelled** (`EXPIRED · gap above zone` — refuse to overpay after an overnight jump).
     - If `open <= stop` → **cancelled** (`EXPIRED · opened below stop` — trade thesis already broke overnight).
     - If no bar exists yet → stays queued one day, then expires (`EXPIRED · no data`).
     - Otherwise → **filled** at `open × 1.0003` (+3 bps slippage baked into the fill price). Debits trade value + regulatory fees **only** (slippage is recorded separately for reporting, never double-counted) from `PaperWallet`, records a deterministic `wallet_transactions` row, opens the position, and emits `FILL_BUY`.
   - Guarded SQL (`WHERE status = 'QUEUED'`) ensures reruns can **never** fill the same order twice.
3. **Step 2 — Deterministic Exits (`exits_step.py`)**
   - Checks every open holding in strict priority order across unreviewed raw daily bars:
     1. **ASM/GSM/T2T Restricted:** Exits if exchange surveillance status flips to `RESTRICTED`.
     2. **Gap-Down Stop:** If `open <= stop_loss`, exits at `open` (`STOP_HIT`, marked gapped).
     3. **Intraday Stop:** Else if `low <= stop_loss`, exits at `stop_loss` (`STOP_HIT`).
     4. **Target 1:** Else if `high >= target_price`, sells 100% at `target_price` (`TARGET_HIT`).  
        *(Why stop before target? With daily bars we can't see whether the high or low happened first during the day — so we always assume the conservative outcome: stop hits first.)*
     5. **Time Exit:** If `days_held >= horizon_days`, exits at `close` (`TIME_EXIT`).
   - Credits proceeds (`fill_price × qty` minus sell regulatory fees; 3 bps slippage is already reflected in `fill_price`) back to `PaperWallet`, computes canonical realised P&L net of both entry and exit costs, sends the exit alert, and logs stop-outs for the 3-day `G12` cooldown.
4. **Step 3 — Mark to Market & Risk Brakes (`mark.py`)**
   - Values every open holding at today's raw closing price to compute total **NAV** (`cash + market value of holdings`), daily return, cumulative return, and drawdown from peak.
   - Evaluates portfolio circuit breakers (`10%` max drawdown, `15%` single-stock cap, `40%` sector cap, daily LLM budget) and the `3%` weekly loss brake.
   - Saves today's snapshot in `nav_history` alongside Nifty 50 close.
5. **Step 4 — Discover & Research (`research.py`, `graph.py`)**
   - Depending on `SCREEN_MODE` (`legacy` / `shadow` / `deterministic`), selects `0` to `8` candidates.
   - Runs the 6-agent LangGraph research team sequentially for each candidate while `daily_cost_usd < DAILY_LLM_BUDGET_USD`. If 0 candidates survive in `deterministic` mode (or universe health halted selection), skips AI research entirely (**$0 cost**).
6. **Step 5 — Levels, 14-Rule Gate & Queue (`decide.py`)**
   - Computes authoritative levels & sizing (`compute_levels_and_size`).
   - Evaluates all 14 gate rules (`G1`–`G14`) using real bar-date freshness and `high == low` circuit-lock checks (`G11`) plus today's existing queued/filled entries and sectors (`G12`), and persists **every** rule's structured pass/fail/unknown audit row (`gate_results` + `gate_evaluations`) — even for skipped stocks, so nothing is a black box.
   - Ranks gate survivors by `(score, net_rr)` and queues up to **2 new entries/day** (max **1 per sector**) into `pending_orders` as `QUEUED` for tomorrow's open.
7. **Step 6 — Publish & Digest (`publish.py`)**
   - Saves `research_reports`, `watchlist_entries`, `run_funnel`, `portfolio_metrics`, and `daily_reports` (marks the run date complete *last*, so crashes before this point can be retried cleanly).
   - Sends the `DIGEST_POST_CLOSE` Slack summary including NAV, near-stop positions (`<= 1.5%` above stop), and the daily funnel line.

---

## 10. The 14-Rule Safety Gate (`G1`–`G14`)

Evaluated in `trader/autopilot/gate.py`. Every single rule must pass to queue a trade — **failing just one skips the stock**. Deterministic checks (`G3`, `G6`, `G7`, `G10`, `G11`) also exist as pure reusable functions so the deterministic screener and final gate share one single source of truth.

| ID | Rule | Category | Default / Limit | What It Protects You From |
| --- | --- | --- | --- | --- |
| `G1` | Autopilot & paper mode | Run state | `AUTOPILOT_ENABLED=true`, `PAPER_TRADING_MODE=true` | Stops all buys instantly when paused or if safety flag is off. |
| `G2` | Circuit breakers | Portfolio | Drawdown `< 10%`, stock `< 15%`, sector `< 40%` | Stops adding risk during a big portfolio slump or over-concentration. |
| `G3` | Clean & liquid | Deterministic | Not ASM/GSM/T2T; `BE` blocked; 20D avg traded value `>= ₹5 Cr` | Avoids surveillance-flagged or thinly traded stocks. Fails closed on `UNKNOWN`. |
| `G4` | Size & cost cap | Portfolio | `qty >= 1`, value `<= 10%` NAV autopilot cap (`<= 15%` hard), cost `<= 1%` | Prevents any single bet from becoming too large or losing too much to fees. |
| `G5` | Slots & cash | Portfolio | Open `< max_positions`; cash covers order + fees | Prevents over-leveraging or holding too many stocks at once. |
| `G6` | Net R:R >= min | Deterministic | `net_rr >= 2.0` (after ~28 bps fees + slippage) | Skips trades whose potential reward isn't at least 2× the risk after costs. |
| `G7` | Stop distance | Deterministic | Swing `<= 8%`, Positional `<= 15%`, Long term `<= 25%` | Rejects stops that are invalid (`<= 0%`) or too wide for your chosen holding period. |
| `G8` | Scorecard threshold | AI-dependent | `weighted_total >= 3.5 / 5.0` | Filters out mediocre companies even if their chart looks flashy. |
| `G9` | Agent agreement | AI-dependent | `3/3` PM `BUY`, `>= 2/3` analysts supportive, debate `!= BEAR` | Requires broad consensus across independent perspectives before buying. |
| `G10` | Event window | Deterministic | No results, ex-date, or board meeting inside window (`EVENT_WINDOW_DAYS + buffer`) | Avoids surprise overnight earnings/event gambles. Fails closed if unreadable (`block`). |
| `G11` | Fresh data & no lock | Deterministic | Latest bar matches `trade_date`; not circuit-locked | Prevents trading on stale prices or frozen stocks. |
| `G12` | Daily & sector limits | Portfolio | `<= 2` new buys/day, `<= 1`/sector, `3`-day cooldown after stop-out | Slows down buying pace, diversifies sectors, and prevents "revenge trading." |
| `G13` | Weekly loss brake | Portfolio | Week return `> -3.0%` of NAV | Automatically pauses new buying until Monday after a rough week. |
| `G14` | Daily LLM budget | Run state | AI spend `< $1.00 / day` | Hard caps daily AI API bills. |

---

## 11. A Complete Worked Example (From Idea to Exit)

Suppose you start with **₹10,00,000** in paper capital, `swing` horizon (`15` days max, `8%` max stop), and `1%` risk per trade (**₹10,000** max planned loss per trade).

1. **Day 1 — Tuesday `18:15 IST` (Signal & Queue):**
   - `TCS` passes discovery, all 6 AI analysts (`Scorecard 4.10/5`, `3/3 PM BUY`), and `compute_levels_and_size` calculates:
     - `entry_low = ₹3,800`, `entry_high = ₹3,850`
     - `stop_loss = ₹3,700` (`stop_distance = ₹150` per share, or `3.9%`)
     - `target1 = ₹4,150`
     - Raw risk-based sizing: `floor(₹10,000 / ₹150) = 66 shares` (`~₹2,54,100`), which exceeds the `10%` autopilot cap (`₹1,00,000`), so the sizer automatically **shrinks `qty`** to `floor(₹1,00,000 / ₹3,850) = 25 shares` (`₹96,250`).
   - All 14 rules (`G1`–`G14`) pass → `TCS` is inserted into `pending_orders` as `QUEUED`. **Cash is still ₹10,00,000.**
2. **Day 2 — Wednesday `18:15 IST` (Fill Check at Open):**
   - `TCS` opened that morning at `₹3,820`.
   - Open-gap check: `₹3,820` is **below** `entry_high × 1.015 = ₹3,907.75` and **above** `stop_loss = ₹3,700` → **valid fill!**
   - Buy fill price includes `+3 bps` slippage: `₹3,820 × 1.0003 = ₹3,821.15`.
   - Cost deducted from `PaperWallet`: `25 × ₹3,821.15 = ₹95,528.75` + `~₹113` regulatory delivery charges = `~₹95,642`.
   - Position is now **OPEN**; `FILL_BUY` Slack alert fires.
3. **Day 5 — Monday `18:15 IST` (Target Exit Check):**
   - During Monday's session, `TCS` traded down to `₹3,890` (safely above `₹3,700` stop) and up to `₹4,160` (`>= ₹4,150` Target 1).
   - Step 2 triggers `TARGET_HIT` at `₹4,150 × 0.9997 = ₹4,148.76` (`-3 bps` sell slippage).
   - Gross proceeds: `25 × ₹4,148.76 = ₹1,03,719.00`, minus sell charges (STT, DP `₹15.93`, exchange/SEBI/GST `~₹123`) = `~₹1,03,596` credited back to `PaperWallet`.
   - Realised **net profit ≈ +₹7,954** (`+2.70R` price move, `~+2.63R` net after fees on `₹3,029` actual fill-to-stop risk), and `TARGET_HIT` Slack alert fires!

*(If instead Monday's low had touched `₹3,690`, Step 2 would have exited at the `₹3,700` stop — capping the loss around `~-₹3,282` after fees instead of letting it spiral further, and putting `TCS` on a 3-day `G12` cooldown.)*

---

## 12. Taxes, Fees & Slippage (Indian Equity Cost Model)

Many beginner simulators pretend trading is free and show fake profits. In India, real delivery trades pay several small government and exchange charges — roughly **0.26%–0.28% round-trip** plus slippage. Our simulator (`trader/ledger/cost_model.py`) uses exact `Decimal` arithmetic based on Zerodha's published NSE fee schedule:

| Charge | Delivery (`CNC` — Active) | Intraday (`MIS` — Reference) | Plain-English Meaning |
| --- | --- | --- | --- |
| **Brokerage** | `₹0` (free) | `min(₹20, 0.03%)` / order | Fee paid to the stockbroker |
| **STT** | `0.1%` on BUY & SELL | `0.025%` on SELL only | Securities Transaction Tax (government tax) |
| **NSE Txn Charge** | `0.00297%` both sides | `0.00297%` both sides | Fee paid to the stock exchange |
| **SEBI Fee** | `₹10 / crore` (`0.0001%`) | `₹10 / crore` (`0.0001%`) | Regulator fee (India's SEC equivalent) |
| **GST** | `18%` on brokerage + txn + SEBI | `18%` on brokerage + txn + SEBI | Goods & Services Tax on service fees |
| **Stamp Duty** | `0.015%` on BUY only | `0.003%` on BUY only | State government transfer tax |
| **DP Charge** | `₹15.93` / stock on SELL | `₹0` | Depository fee to move shares out of Demat |
| **Slippage Buffer** | `3 bps` (`0.03%`) per leg | `3 bps` (`0.03%`) per leg | Allowance for realistic market fill price |
| **Total Benchmark** | **~25.5–28 bps** *(regulatory)* | **~10.6–13 bps** *(regulatory)* | Approximate round-trip fee drag |

---

## 13. Data Sources, Reliability & Alerts

### Market & News Data
- **Official NSE Bhavcopy (`bhavcopy.py`, `eod_store.py`, `nse/`):** Primary prices come straight from `nsearchives.nseindia.com` (`sec_bhavdata_full_{ddmmyyyy}.csv`, falling back to UDiFF Common Bhavcopy ZIP + `MTO` delivery file) via a custom resilient HTTP client (cookie warm-up, browser headers, timeouts, exponential-backoff retries).
  - Existing Nifty 500 execution uses **`bhavcopy_bars`** (raw prices for Steps 1–3, backward-adjusted prices at 3% threshold for Step 4 indicators).
  - Full-EQ deterministic screening uses **`eod_bars`** (all `EQ` stocks, >2% corporate-action back-adjustment + 5-session cooldown).
  - `yfinance` serves as a cloud-block single-day price fallback, for **7-day cached fundamental ratios** (`trader/ingestion/fundamentals.py`, with `as_of_date`, `data_staleness_days`, and `heldPercentInsiders` labeled as a promoter-holding proxy), and for event calendars (`G10`).
- **18 RSS News Feeds + Fallback (`news.py`, `dedup.py`):** Pulls titles, links, and short summaries (never full article bodies) from **NSE Official** (6 feeds), **Economic Times** (6), **Livemint** (2), and **Business Standard** (4), cached **once per feed for 1 hour** so all candidates reuse the same downloads. Matches tickers via manual aliases, auto-normalized company names (stripping legal/generic suffixes like `Limited` or `Industries`), and word-boundary regex for short symbols (`<= 4` chars), over a **~72-hour window** anchored to `trade_date` with `age_hours` attached. If all 18 primary feeds return 0 hits, falls back to a Google News RSS query. Duplicate stories are collapsed using `rapidfuzz` `token_set_ratio` at an `85%` similarity threshold, and `fetch_sector_news` supplies macro/sector headlines to `FundamentalsAgent` when ticker news is quiet.
- **Historical `TRADE_DATE` Caveat:** Price bars, indicators, levels, and the deterministic screen are strictly point-in-time (`<= trade_date`). External feeds (`yfinance` fundamentals/calendars, live RSS feeds, NSE FII/DII, and ASM/GSM lists) reflect the **current** snapshot only — use `replay_screen.py` for multi-month historical testing.

### Failure Safety & Alerting
- **Idempotency everywhere:** Every table has a unique key (e.g., `(instance_id, date, symbol)`). Rerunning a job never duplicates positions, fills, alerts, wallet rows, or funnel records.
- **Multi-instance isolation:** Every row carries an `instance_id` (default `'main'`), so separate paper portfolios can coexist safely in one database.
- **Slack Noise Control:** Every alert starts with `PAPER · <date> · [<SEVERITY>] <KIND>` and is deduplicated in Postgres (`alerts`). If more than 8 individual alerts fire in one run, the first 5 are sent and the rest are bundled into one `ROLLUP_ALERTS` summary.
- **Key Operational Alerts:** `FILL_BUY`, `ORDER_EXPIRED`, `STOP_HIT`, `TARGET_HIT`, `TIME_EXIT`, `CIRCUIT_BREAKER`, `WEEKLY_LOSS_BRAKE`, `DATA_STALE`, `GATE_DATA_UNKNOWN` (>30% of gated candidates had `UNKNOWN` data), `UNIVERSE_DEGRADED` (Bhavcopy missing or <70% of 20D median in `deterministic` mode), `DIGEST_PRE_MARKET`, `DIGEST_POST_CLOSE`, `WEEKLY_REVIEW`, and `RUN_FAILED`.

---

## 14. The Saturday Weekly Review & Self-Improvement Loop

Every Saturday at `10:13 IST`, `python -m trader.weekly_review` runs a thorough, **fully deterministic** diagnostic checkup on the week (an optional AI-written narrative summary exists, strictly **off by default**). It asks: *"Why did we take — or miss — trades this week, and is the system healthy?"*

It analyzes:
- **Pipeline funnel:** How many stocks started -> eligible -> setup-qualified -> researched -> PM `BUY` -> passed gates -> queued -> filled.
- **Data vs strategy blockers:** Separates broken/missing data failures (`UNKNOWN` ASM/GSM, unreadable calendars, stale bars) from genuine strategy rejections (R:R too low, score too low, stop too wide).
- **Threshold sensitivity & near-miss replays:** Shows which stocks *barely* missed passing a gate and how hypothetical rule changes would have behaved.
- **Agent behaviour & data health:** Checks AI fallback/schema error rates, vote agreement, and Bhavcopy coverage.
- **Market regime & performance:** Compares portfolio NAV against Nifty 50 alongside the **evaluation clock** (tracking progress toward statistically meaningful closed-trade counts).
- **Config diff & deduplicated lessons:** Flags any settings changes and records concise lessons fed back into Step 0's context next week.

### Human-in-the-Loop Rule Proposals
The weekly review **can never change trading rules on its own**. It may propose gentle adjustments only on **4 whitelisted keys** (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`). Every proposal stays inactive until a **human manually approves it** on the `/review` page. Core safety rails (`PAPER_TRADING_MODE`, max position caps, drawdown breakers, cost model) can **never** be overridden automatically.

---

## 15. Wallet Architecture, Profiles & Roadmap

### Investor Profile Horizons (`trader/config/rules.py`)
You can configure how patient or aggressive your paper portfolio is on `/profile`:

| Horizon | Max Holding Period | Max Stop-Loss Distance | Best Mental Model |
| --- | --- | --- | --- |
| **`swing`** *(default)* | `15` trading days (~3 weeks) | `8%` | Short, tactical moves |
| **`positional`** | `126` trading days (~6 months) | `15%` | Medium-term trends |
| **`long_term`** | `365` trading days (~1 year) | `25%` | Patient multi-quarter holds |

### Wallet Isolation & Simulation Mode
- **`PaperWallet` (`trader/wallet/paper_wallet.py`):** Models paise-accurate cash debits/credits, insufficient-balance guards, and logs every single rupee movement in `wallet_transactions`.
- **`BrokerWallet`:** Reserves the exact same software interface for possible future live execution — currently completely unused.
- **Mock Mode (`IS_MOCK=true`):** Lets developers run the entire pipeline end-to-end with synthetic prices, news, calendars, and AI replies for fast zero-cost testing.

### Roadmap
- **Phase 1 — Autopilot Paper Trading (Active):** Real NSE data, full-EQ deterministic screening option (`SCREEN_MODE`), 6-agent LangGraph research, 14-rule gate, `PaperWallet`, Postgres audit trail, Slack alerts, read-only replay tool, and Saturday diagnostic review.
- **Phase 2 — Live Execution (Future):** Only considered after long-term, multi-month paper trading proves stable performance, low error rates, and disciplined risk control — routed behind `BrokerWallet`.

---

## 16. Plain-English Glossary (A–Z)

- **ASM / GSM:** NSE watchlists for stocks exhibiting unusual volatility or surveillance flags. New buys are blocked.
- **ATR14 (Average True Range):** Average daily price swing (including overnight gaps) over the last 14 trading days.
- **Backfill:** Downloading historical past days of price data to fill our database before running scans or replays.
- **Bhavcopy:** The official daily end-of-day price & volume summary file published by NSE after market close.
- **Breakout:** Price closing above its highest price of the prior 20 trading days on heavier-than-normal volume (`>= 1.5×` median).
- **Circuit Breaker:** Automatic safety brake that stops new buying if portfolio losses, stock concentration, sector exposure, or AI spend cross hard limits.
- **CNC (Cash and Carry):** Regular delivery stock investing (buy and hold across days/weeks).
- **Corporate Action:** A company event like a stock split or bonus share issue that changes share count and price mathematically without changing true company value.
- **Deterministic:** Pure math/code rules where the exact same inputs **always** produce the exact same output — zero randomness, zero mood swings.
- **Drawdown:** How far your portfolio value has fallen below its highest-ever peak (e.g. from ₹10L peak down to ₹9.5L = `5%` drawdown).
- **Fail Closed:** When unsure or missing data, default to **saying NO** (skipping the trade) rather than taking a blind risk.
- **FII / DII:** Foreign Institutional Investors and Domestic Institutional Investors (mutual funds, insurers, pension funds) — the giant players whose buying/selling moves the market.
- **Gap Up / Gap Down:** When a stock opens much higher or lower than yesterday's close due to overnight news.
- **Idempotent:** Safe to run twice — running the same job again won't double-buy, double-count, or duplicate alerts.
- **ISIN:** A unique 12-character global ID code for every security. In India, company shares start with `INE`, while mutual funds/ETFs start with `INF`.
- **Liquidity:** How easily a stock can be bought or sold without sharply moving its price (measured by 20-day average rupee traded value).
- **LLM (Large Language Model):** An AI model (like Gemini or Claude) used here for reading, summarizing, debating, and scoring — never for cash or execution math.
- **Mark to Market (MTM):** Recalculating the live value of everything you hold using today's closing prices.
- **NAV (Net Asset Value):** Total portfolio worth = `uninvested cash + current market value of all open shares`.
- **Point-in-Time / No Lookahead:** Evaluating a past date strictly using *only* information that actually existed on or before that date (no peeking at tomorrow's prices).
- **Pullback:** A temporary dip toward a rising stock's moving average (`SMA20`/`SMA50`) followed by a bounce back above `SMA20`.
- **R:R (Reward-to-Risk) / R-Multiple:** Profit upside divided by stop-loss downside (`+2R` = earned 2× your risked amount; `-1R` = lost 1× your risked amount).
- **Relative Strength (`RS`):** How strongly a stock outperformed (or lagged) the Nifty 50 over ~3 months (`63` sessions).
- **Shadow Mode:** Running a new algorithm quietly beside the live one to compare results without changing any real/paper decisions yet.
- **Slippage:** The tiny unfavorable price difference between the price on paper and the realistic fill price in the market (`3 bps` = `0.03%` per side).
- **Stop-Loss:** A pre-agreed exit price that cuts a losing trade early to protect your remaining capital.
- **Survivorship Bias:** A classic backtesting trap where you test the past using only today's surviving winners (ignoring companies that fell out or got delisted). Building each day's universe from that day's own Bhavcopy eliminates it.
- **Target 1 (`T1`):** The primary profit-taking price; touching it sells the entire paper position automatically.
