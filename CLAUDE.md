# CLAUDE.md — Quants Autopilot Paper Trader

Read `docs/README.md` first before making changes.

## Ground Rules
- **Paper-only**: `PAPER_TRADING_MODE=true` is enforced at every entry point. Never import or call Kite broker order APIs.
- **Code does money, LLMs propose**: Fills, exits, sizing, gate checks, NAV, P&L, and Slack alerts are deterministic Python. LLMs never compute prices, quantities, or fills.
- **Additive migrations only**: Add numbered files under `supabase/migrations/`. Never drop or rewrite existing tables.
- **Secrets stay out of git**: Use env vars / GitHub Actions Secrets / Vercel env. Update `.env.example` and `docs/07-config.md` for new vars.
- **Dashboard design**: Use `@polaris-frame/ui` (`AdminShell`) and Tailwind v4 tokens in `dashboard/app/globals.css`. Add no UI libraries.

## Repo Map
- `trader/daily_run.py` — Post-close job entry point (18:15 IST Mon–Fri)
- `trader/pre_market.py` — Pre-market Slack digest (08:23 IST Mon–Fri)
- `trader/weekly_review.py` — Weekly review job (10:13 IST Sat)
- `trader/orchestration/` — `runner.py`, `graph.py` (research only), `steps/` (Steps 0–6)
- `trader/ledger/` — `paper_trade.py` (`fill_pending_order`), `exits.py`, `cost_model.py`, `circuit_breaker.py`
- `trader/levels/`, `trader/autopilot/`, `trader/discovery/`, `trader/alerts/`, `trader/review/`
- `trader/storage/postgres.py` — Supabase/Postgres persistence (scoped by `INSTANCE_ID`)
- `dashboard/` — Next.js 14 App Router reading Postgres directly (`lib/supabase-data.ts`)
- `docs/` — Numbered documentation (`docs/README.md`)

## Commands
```bash
# Python tests (offline)
.venv/bin/pytest -q

# Python lint
.venv/bin/ruff check .

# Dashboard checks
cd dashboard && npm run type-check && npm run lint && npm run build
```

## Conventions
- `simulate_fill` is quarantined to `fill_pending_order`, `execute_exit`, and tests — never call it from `orchestration/`.
- Every query and write filters by `INSTANCE_ID` (default `'main'`; enforced via migrations `009`–`011`).
- Use `IS_MOCK=true` for offline end-to-end testing (see `docs/MOCK_E2E_GUIDE.md`).
