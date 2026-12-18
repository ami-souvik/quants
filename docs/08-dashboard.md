# 08 · Dashboard

> Answers: What each dashboard page displays, which tables it reads, and what writes it can trigger.  
> Verified against commit: `f98ba35` (Phase 3)

The dashboard is a Next.js 14 App Router app styled with `@polaris-frame/ui` (`AdminShell`) and Tailwind v4. It reads Supabase Postgres directly via `dashboard/lib/supabase-data.ts` and never runs trading logic.

## Pages

| Route | Purpose | Tables Read | Writes Triggered | Empty State |
| --- | --- | --- | --- | --- |
| `/` | Portfolio NAV, open CNC positions, queued orders, alerts | `nav_history`, `positions`, `pending_orders`, `alerts`, `profile`, `portfolio_metrics` | None | `FLAT` / `NO QUEUED ORDERS` |
| `/watchlist` | Daily scan candidates, run funnel & gate blocks, scores, autopilot status | `watchlist_entries`, `run_context` | None | `FLAT` |
| `/stock/[symbol]` | Deep dive: thesis, levels, 6-bar scorecard, expandable 14-rule gate breakdown, agent research & debate | `research_reports`, `gate_results`, `gate_evaluations`, `watchlist_entries` | None | `FLAT` |
| `/decisions` | Legacy per-agent debate view (removed from primary nav; content now on `/stock/[symbol]` and `/report`) | `decisions`, `trades` | None | Empty state |
| `/review` | Weekly diagnostic report: verdict banner, Copy analysis JSON, findings & separate engineering actions, funnel bars, data-vs-strategy blocker table, sensitivity, counterfactual near-misses, agent behaviour, data health, performance vs Nifty 50, evaluation clock, config diff, deduplicated lessons, rule proposals | `weekly_reports`, `positions`, `lessons`, `rule_proposals`, `nav_history` | `POST /api/review/proposals/[id]/decision` | Per-panel empty states |
| `/metrics` | Sharpe, Sortino, drawdown, benchmarks, agent hit rate | `portfolio_metrics`, `nav_history` | None | Empty state |
| `/logs` | Structured run logs | `daily_logs` | None | Empty state |
| `/report` | Daily run report & macro summary | `daily_reports` | None | Empty state |
| `/profile` | Horizon, risk %, max positions, capital, autopilot & Slack switches | `profile` | `PUT /api/profile`, `POST /api/alerts/test` | Defaults shown |
| `/how-it-works` | Six-layer system overview | None (static) | None | Always renders |

## Write Endpoints (Server-Side Only)
- `PUT /api/profile` — saves investor profile for `INSTANCE_ID`
- `POST /api/autopilot` — toggles `autopilot_enabled`
- `POST /api/alerts/test` — sends a test Slack message using server-side `SLACK_WEBHOOK_URL`
- `POST /api/review/proposals/[id]/decision` — approves/rejects whitelisted overrides (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`)

## Where in code
- [supabase-data.ts](file:///Users/macbookair/Documents/projects/quants/dashboard/lib/supabase-data.ts)
- [AppAdminShell.tsx](file:///Users/macbookair/Documents/projects/quants/dashboard/components/AppAdminShell.tsx)
