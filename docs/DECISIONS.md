# Architecture Decision Records

> Answers: Why key design choices were made and their consequences.  
> Verified against commit: `e433379` (Phase 5)

- **Next-open fills over same-day close fills**: Post-close runs happen after 15:30 IST, so filling at that same close is impossible in live markets. Queuing orders for the next session's open (+3 bps slippage and gap-cancel rule) prevents look-ahead bias.
- **Deterministic rules gate over LLM confidence**: Model self-reported confidence is uncalibrated. Entry decisions are gated strictly by `G1`–`G14` in `autopilot/gate.py`.
- **Autopilot-only v1**: Eliminates manual approval bottlenecks while keeping a one-switch kill (`AUTOPILOT_ENABLED` / `/profile`).
- **Serverless stack (GitHub Actions + Supabase Postgres + Vercel)**: Replaced Docker, ECS, DynamoDB, S3, and Redis for zero idle cost and simpler operations.
- **Keep entry-point names (`daily_run.py`, `pre_market.py`)**: Avoids churn across workflows, docs, and the Vercel watchdog.
