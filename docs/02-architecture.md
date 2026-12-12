# 02 · Architecture

> Answers: How the three scheduled jobs, data stores, and Python/Next.js modules fit together.  
> Verified against commit: `e433379` (Phase 5)

## Scheduled Jobs

| Job | Schedule (IST) | Workflow | Entry Point |
| --- | --- | --- | --- |
| Post-close pipeline | 16:30 Mon–Fri (`0 11 * * 1-5` UTC) | `.github/workflows/post_close.yml` | `python -m trader.daily_run` |
| Pre-market digest | 08:30 Mon–Fri (`0 3 * * 1-5` UTC) | `.github/workflows/pre_market.yml` | `python -m trader.pre_market` |
| Weekly review | 10:00 Sat (`30 4 * * 6` UTC) | `.github/workflows/weekly_review.yml` | `python -m trader.weekly_review` |
| Watchdog | 18:00 Mon–Fri (`30 12 * * 1-5` UTC) | Vercel Cron | `/api/cron/watchdog` |

## Daily Cycle Across Jobs

```mermaid
flowchart LR
    PostClose["16:30 IST Post-Close (daily_run.py)"] -->|"Queues pending_orders"| Postgres[("Supabase Postgres")]
    Postgres -->|"08:30 IST reads queued orders"| PreMarket["08:30 IST Pre-Market (pre_market.py)"]
    PreMarket -->|"DIGEST_PRE_MARKET"| Slack["Slack Webhook"]
    PostClose -->|"Fills at next open + alerts"| Slack
    Postgres -->|"Saturday 10:00 IST"| Weekly["Weekly Review (weekly_review.py)"]
    Postgres -->|"Read-only UI"| Dashboard["Next.js Dashboard (Vercel)"]
```

## Six Steps Inside Post-Close

```mermaid
flowchart TD
    S0["Step 0: Preflight & Freshness"] --> S1["Step 1: Settle Queued Orders at Open"]
    S1 --> S2["Step 2: Deterministic Exits (Stop/Target/Time)"]
    S2 --> S3["Step 3: Mark to Market & Breakers"]
    S3 --> S4["Step 4: Discover & LangGraph Research (LLM)"]
    S4 --> S5["Step 5: Levels, Sizing & 14-Rule Gate"]
    S5 --> S6["Step 6: Publish Reports & Post-Close Digest"]
```

## Where in code
- [post_close.yml](file:///Users/macbookair/Documents/projects/quants/.github/workflows/post_close.yml)
- [pre_market.yml](file:///Users/macbookair/Documents/projects/quants/.github/workflows/pre_market.yml)
- [weekly_review.yml](file:///Users/macbookair/Documents/projects/quants/.github/workflows/weekly_review.yml)
