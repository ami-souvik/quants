# 05 · Data Model & Migrations

> Answers: Every Postgres table, who writes/reads it, its idempotency key, and migration history.  
> Verified against commit: `82daa34` (Phase 1)

Every table is scoped by `instance_id` (default `'main'`).

## Tables

| Table | Writer(s) | Reader(s) | Idempotency Key | Created / Altered By |
| --- | --- | --- | --- | --- |
| `profile` | Dashboard `/api/profile`, `/api/autopilot` | Step 0, Portfolio, Profile | `instance_id` | `003_autopilot_v1.sql` |
| `pending_orders` | Step 5 (insert), Step 1 (status update) | Step 0, Pre-market, Portfolio | `(instance_id, created_date, symbol)` | `003_autopilot_v1.sql` |
| `positions` | Step 1 (open), Step 2 (close) | Step 0, Portfolio, Review, Metrics | `id` (unique OPEN `(instance_id, ticker)`) | `schema.sql`, `003`, `009`, `010` |
| `trades` | Step 1 (`ENTRY`), Step 2 (`EXIT`) | Metrics, Review, G12 | `trade_id` | `schema.sql`, `003_autopilot_v1.sql` |
| `nav_history` | Step 3 | Portfolio (`NavChart`), Analytics | `(instance_id, date)` | `schema.sql`, `002`, `003`, `010`, `011` |
| `portfolio_metrics` | Step 6 | Portfolio, Analytics | `(instance_id, run_date)` | `002_precomputed_metrics.sql`, `003`, `011` |
| `decisions` | Step 4 (`persist_postgres` node) | Decisions, Report | `(instance_id, date, ticker, agent)` | `schema.sql`, `003_autopilot_v1.sql`, `011` |
| `research_reports` | Step 6 | Stock deep dive (`/stock/[symbol]`) | `(instance_id, date, symbol)` | `003_autopilot_v1.sql` |
| `gate_results` | Step 5 | Stock deep dive (`GateChecklist`), Review | `(instance_id, date, symbol)` | `003_autopilot_v1.sql` |
| `watchlist_entries` | Step 6 | Watchlist (`/watchlist`), Pre-market | `(instance_id, date, symbol)` | `003_autopilot_v1.sql` |
| `daily_reports` | Step 6 | Report (`/report`), Watchdog | `(instance_id, run_date)` | `schema.sql`, `003_autopilot_v1.sql`, `011` |
| `daily_logs` | `daily_run.py` | Logs (`/logs`) | `(instance_id, run_datetime)` | `schema.sql`, `003_autopilot_v1.sql`, `011` |
| `alerts` | `alerts/slack.py` | Portfolio (`AlertFeed`) | `dedupe_key` | `003_autopilot_v1.sql` |
| `lessons` | `weekly_review.py` | Step 0 (`lessons_context`), Review | `id` (`week_start`) | `003_autopilot_v1.sql` |
| `rule_proposals` | `weekly_review.py`, Dashboard | Review (`/review`) | `id` | `003_autopilot_v1.sql` |
| `rule_overrides` | Dashboard proposal approval | Step 0 (`get_effective_rules`) | `(instance_id, key)` | `003_autopilot_v1.sql` |
| `wallet_transactions` | `PaperWallet` (`on_transaction` hook) | Audit / multi-tenant cash history | `tx_id` (`instance_id`) | `004_wallet.sql` |
| `bhavcopy_bars` | `sync_bhavcopy_history` / Step 0 | Steps 0–4 (raw execution & adjusted scan/TA) | `(trade_date, symbol, series)` | `005_bhavcopy_bars.sql` |
| `bhavcopy_ingest_log` | `upsert_bhavcopy_bars` | Coverage & SHA-256 audit | `trade_date` | `005_bhavcopy_bars.sql` |
| `gate_evaluations` | Step 5 (`decide.py`) | Audit queries, `v_gate_failures_7d`, `v_g6_detail` | `(instance_id, date, symbol, gate_id)` | `006_gate_evaluations_and_run_context.sql` |
| `run_context` | Step 6 / Runner | Audit queries, funnel & effective rules snapshot | `(instance_id, date)` | `006_gate_evaluations_and_run_context.sql` |
| `run_funnel` | Step 6 (`publish.py`) | Weekly review funnel & health modules | `(instance_id, run_date)` | `007_weekly_review_diagnostics.sql`, `008_deterministic_screen.sql` |
| `weekly_reports` | `weekly_review.py` | Dashboard `/review`, Slack digest, config diff | `(instance_id, week_start)` | `007_weekly_review_diagnostics.sql` |
| `eod_bars` | `backfill_bhavcopy.py`, daily sync | Deterministic screen & replay | `(symbol, date)` | `008_deterministic_screen.sql` |
| `corporate_action_events` | `eod_store.py` | Eligible universe cooldown | `(symbol, date)` | `008_deterministic_screen.sql` |
| `screen_results` | Step 4/5 (`shadow` / `deterministic`) | Screening diagnostics & audit | `(instance_id, date, symbol)` | `008_deterministic_screen.sql` |

## Migrations

1. `supabase/schema.sql` — Base schema + Better Auth tables + full snapshot.
2. `supabase/migrations/002_precomputed_metrics.sql` — Precomputed `portfolio_metrics` and Nifty columns on `nav_history`.
3. `supabase/migrations/003_autopilot_v1.sql` — Autopilot v1 tables, `instance_id`, exit tracking on `positions`/`trades`.
4. `supabase/migrations/004_wallet.sql` — Persistent `wallet_transactions` audit ledger per `instance_id`.
5. `supabase/migrations/005_bhavcopy_bars.sql` — Shared `bhavcopy_bars` OHLCV + delivery store and `bhavcopy_ingest_log` audit table.
6. `supabase/migrations/006_gate_evaluations_and_run_context.sql` — Per-gate `gate_evaluations` table, `run_context` snapshot table, and read-only views `v_gate_failures_7d` & `v_g6_detail`.
7. `supabase/migrations/007_weekly_review_diagnostics.sql` — `run_funnel`, `weekly_reports`, additive structured values/levels/cause on `gate_results` & `gate_evaluations`, and idempotency hash columns on `lessons` & `rule_proposals`.
8. `supabase/migrations/008_deterministic_screen.sql` — `eod_bars`, `corporate_action_events`, `screen_results`, and nullable screen funnel columns on `run_funnel`.
9. `supabase/migrations/009_positions_key_and_state_integrity.sql` — Surrogate `id` PK on `positions` and partial unique index on `(instance_id, ticker) WHERE status = 'OPEN'`.
10. `supabase/migrations/010_nav_peak_and_entry_cost.sql` — Persisted `peak_nav_inr` on `nav_history` and `entry_cost_inr` on `positions`.
11. `supabase/migrations/011_instance_isolation_keys.sql` — Include `instance_id` in PK/UNIQUE keys for `nav_history`, `portfolio_metrics`, `daily_reports`, `daily_logs`, and `decisions`.

## Read-Only State Audit

Before applying migrations `009`–`011` to any existing database, take a `pg_dump` backup and run:

```bash
python -m trader.scripts.audit_state --instance main
```

## Where in code
- [schema.sql](file:///Users/macbookair/Documents/projects/quants/supabase/schema.sql)
- [002_precomputed_metrics.sql](file:///Users/macbookair/Documents/projects/quants/supabase/migrations/002_precomputed_metrics.sql)
- [003_autopilot_v1.sql](file:///Users/macbookair/Documents/projects/quants/supabase/migrations/003_autopilot_v1.sql)
- [postgres.py](file:///Users/macbookair/Documents/projects/quants/trader/storage/postgres.py)
