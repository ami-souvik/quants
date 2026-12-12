# Quants Autopilot Paper Trader — Runbook

## 1. How to pause Autopilot immediately

Any of the following stops new entries immediately (open-position exits and alerts continue running):

1. **Dashboard**: Open `/profile`, uncheck **Autopilot paper trading**, and click **Save profile**.
2. **API**:
   ```bash
   curl -X POST https://<dashboard-host>/api/autopilot \
     -H "Content-Type: application/json" \
     -d '{"enabled": false}'
   ```
3. **Environment variable**: Set `AUTOPILOT_ENABLED=false` in GitHub Actions secrets/variables or `.env`.

## 2. What each Slack alert means

Every message starts with `PAPER · <YYYY-MM-DD> · [<SEVERITY>] <KIND>`:

| Kind | Severity | Meaning & action |
| --- | --- | --- |
| `FILL_BUY` | ACTION | A queued order filled at the session open (+3 bps slippage). Verify levels in `/stock/<SYMBOL>`. |
| `STOP_HIT` | ACTION | Position hit its stop-loss (or gapped below at open) and was closed. |
| `TARGET_HIT` | ACTION | Position reached Target 1 and was closed. |
| `TIME_EXIT` | ACTION | Position reached its horizon day limit and was closed at close. |
| `ORDER_EXPIRED` | INFO | Queued order cancelled at open because it gapped >1.5% above entry zone or opened below stop. |
| `CIRCUIT_BREAKER` | URGENT | Drawdown (10%), concentration (15%), sector (40%), or LLM budget breaker tripped. Buys are blocked. |
| `WEEKLY_LOSS_BRAKE` | URGENT | Weekly loss exceeded 3% of NAV. New entries paused until next Monday. |
| `RUN_FAILED` | URGENT | A scheduled job errored or produced no data. Inspect GitHub Actions logs / `/logs`. |
| `DATA_STALE` | URGENT | Price feed is older than one trading day. Entries blocked by G11. |
| `DIGEST_PRE_MARKET` | INFO | 08:30 IST summary of queued orders and today's watchlist. |
| `DIGEST_POST_CLOSE` | INFO | 16:30 IST summary of NAV, drawdown, open positions, and positions within 1.5% of stop. |
| `WEEKLY_REVIEW` | INFO | Saturday 10:00 IST summary of closed trades, lessons, and pending rule proposals at `/review`. |

> Note: The engine uses end-of-day candles, so alerts are sent post-close / pre-market — never mid-session.

## 3. How to rerun a failed job

Jobs are idempotent and deduplicate fills and alerts by `(instance_id, date, symbol)`:

- **GitHub Actions**: Go to **Actions → Post-Close Daily Pipeline** (or Pre-Market / Weekly Review) → **Run workflow**.
- **Local CLI**:
  ```bash
  TRADE_DATE=2026-06-02 DRY_RUN=false .venv/bin/python -m trader.daily_run
  ```

## 4. How to start a second isolated instance (e.g., rules-only baseline)

1. Run migration `supabase/migrations/003_autopilot_v1.sql` once against your Postgres database.
2. Set `INSTANCE_ID=rules_baseline` (default is `main`) in the second runner's environment and in a second dashboard deployment.
3. All tables (`profile`, `watchlist_entries`, `research_reports`, `gate_results`, `pending_orders`, `positions`, `trades`, `nav_history`, `alerts`, `lessons`, `rule_proposals`, `rule_overrides`) filter by `instance_id`, keeping both instances isolated in the same database.
