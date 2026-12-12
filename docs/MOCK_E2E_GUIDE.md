# End-to-End Mock Environment Guide (`IS_MOCK=true`)

This guide walks through running the complete 6-step Quants Autopilot Paper Trader flow locally using deterministic mock market data and mock LLM responses (`IS_MOCK=true`), isolated from your `main` instance via `INSTANCE_ID=mock`.

No external market feeds or LLM APIs are called.

---

## Step 1: Apply the database migration (one-time)

Run the additive migration against your Postgres/Supabase database (`DATABASE_URL` from `.env`):

```bash
source .env
psql "$DATABASE_URL" -f supabase/migrations/003_autopilot_v1.sql
```

*(If `psql` is not installed locally, paste the contents of `supabase/migrations/003_autopilot_v1.sql` into the Supabase SQL Editor and execute it.)*

---

## Step 2: Run Day 1 Post-Close (discover, score, gate & queue orders)

Runs Steps 1–6 with mock market data and mock LLM responses, and queues passing trades in `pending_orders` for the next session's open:

```bash
IS_MOCK=true INSTANCE_ID=mock TRADE_DATE=2026-06-02 .venv/bin/python -m trader.daily_run
```

---

## Step 3: Run Pre-Market Digest (08:30 IST job)

Reads the queued orders and watchlist from Step 2 and logs/sends the `DIGEST_PRE_MARKET` alert:

```bash
IS_MOCK=true INSTANCE_ID=mock TRADE_DATE=2026-06-03 .venv/bin/python -m trader.pre_market
```

---

## Step 4: Run Day 2 Post-Close (fills queued orders at open + checks exits)

Fills the orders queued on `2026-06-02` at `2026-06-03`'s open + 3 bps slippage, checks stop/target exits, marks to market, and runs the next candidate scan:

```bash
IS_MOCK=true INSTANCE_ID=mock TRADE_DATE=2026-06-03 .venv/bin/python -m trader.daily_run
```

---

## Step 5: Run Weekly Review (Saturday 10:00 IST job)

Computes closed-trade stats, writes advisory lessons, and generates any whitelisted rule proposals:

```bash
IS_MOCK=true INSTANCE_ID=mock .venv/bin/python -m trader.weekly_review
```

---

## Step 6: Start the Dashboard with `MOCK DATA` indicator

Start the Next.js dashboard pointing at the `mock` instance with `IS_MOCK=true`:

```bash
cd dashboard
IS_MOCK=true NEXT_PUBLIC_IS_MOCK=true INSTANCE_ID=mock npm run dev
```

Open **http://localhost:3000** in your browser. You will see:
- **`MOCK DATA`** brand badge and **`MOCK DATA MODE ACTIVE`** banner across all pages
- **Portfolio (`/`)**: Open delivery positions (`CNC`), NAV, queued orders for next open, and recent alerts
- **Watchlist (`/watchlist`)**: Today's scanned candidates with triggers, scores, and `QUEUED FOR OPEN` / `SKIPPED` chips
- **Deep Dive (`/stock/DIXON`)**: 6-dimension scorecard, deterministic levels/sizing, and the 14-rule Autopilot Gate checklist
- **Profile (`/profile`)**: Horizon, risk per trade, max positions, and Autopilot ON/OFF switch
- **Review (`/review`)**: Sample-size progress bar, lessons, and rule proposals

---

## Cleanup: Remove only `mock` instance data

Because every query is scoped by `INSTANCE_ID`, your `main` data is untouched. To delete only the `mock` instance rows:

```bash
psql "$DATABASE_URL" -c "
DELETE FROM watchlist_entries WHERE instance_id='mock';
DELETE FROM research_reports WHERE instance_id='mock';
DELETE FROM gate_results WHERE instance_id='mock';
DELETE FROM pending_orders WHERE instance_id='mock';
DELETE FROM alerts WHERE instance_id='mock';
DELETE FROM lessons WHERE instance_id='mock';
DELETE FROM rule_proposals WHERE instance_id='mock';
DELETE FROM rule_overrides WHERE instance_id='mock';
DELETE FROM profile WHERE instance_id='mock';
"
```
