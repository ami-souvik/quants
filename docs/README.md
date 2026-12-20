# Quants Autopilot Paper Trader — Documentation

> Answers: Where to start reading and where to find answers to common questions.  
> Verified against commit: `e433379` (Phase 5)

Quants is a **personal, paper-only** research and autopilot trading system for Indian equities (NSE/BSE). Real money is never touched and no broker order methods are imported or called.

## 10-Minute Reading Path
1. [01-overview.md](01-overview.md) — Principles, safety rails, and non-goals
2. [03-daily-flow.md](03-daily-flow.md) — The 6-step post-close cycle (Steps 0–6)
3. [04-autopilot-gate.md](04-autopilot-gate.md) — Rules `G1`–`G14`, open-gap rule, and exit rules

## Full Reading Order

| Doc | Topic |
| --- | --- |
| [01-overview.md](01-overview.md) | Purpose, principles, safety rails |
| [02-architecture.md](02-architecture.md) | Three scheduled jobs, stores, Mermaid diagrams |
| [03-daily-flow.md](03-daily-flow.md) | Steps 0–6, catch-up, worked trade example |
| [04-autopilot-gate.md](04-autopilot-gate.md) | Rules G1–G14, open-gap check, exit rules |
| [05-data-model.md](05-data-model.md) | Postgres tables, idempotency keys, migrations |
| [06-alerts.md](06-alerts.md) | Slack alert catalogue and dedupe keys |
| [07-config.md](07-config.md) | Env vars, settings, profile fields |
| [08-dashboard.md](08-dashboard.md) | Next.js pages, tables read, server-side writes |
| [09-modules.md](09-modules.md) | Python package map and test coverage |
| [10-operations.md](10-operations.md) | Runbook: pause, rerun, backfill, instances |
| [11-testing.md](11-testing.md) | Test layers and mock E2E guide |
| [12-evaluation.md](12-evaluation.md) | Shakedown and evaluation protocol |
| [13-weekly-review.md](13-weekly-review.md) | Weekly diagnostic report guide & zero-trade example |
| [14-bhavcopy-and-parquet-archive.md](14-bhavcopy-and-parquet-archive.md) | Bhavcopy tracking, splits, and rolling GitHub Release Parquet archive |
| [GLOSSARY.md](GLOSSARY.md) | Trading & system terms |
| [DECISIONS.md](DECISIONS.md) | Architecture decision records |
| [MOCK_E2E_GUIDE.md](MOCK_E2E_GUIDE.md) | Running the full flow with `IS_MOCK=true` |
| [CHANGELOG.md](CHANGELOG.md) | Pass 2 baseline & changes |
| [CLEANUP_LOG.md](CLEANUP_LOG.md) | Deleted files with proof & owner decisions |

## Common Questions
- *"Why didn't it buy X?"* → Check `/stock/X` Gate Checklist or [04-autopilot-gate.md](04-autopilot-gate.md).
- *"What does this Slack alert mean?"* → See [06-alerts.md](06-alerts.md).
- *"How do I pause autopilot or rerun a day?"* → See [10-operations.md](10-operations.md).
