# Orchestration Steps

Each module in this package implements one step of the 16:30 IST post-close pipeline:

- `preflight.py` — Step 0: paper mode, holiday, idempotency, profile/ledger load, data freshness
- `settle_orders.py` — Step 1: fill queued orders at session open + 3 bps, gap & no-data expiry
- `exits_step.py` — Step 2: deterministic stop, target, and horizon time exits
- `mark.py` — Step 3: mark-to-market NAV, circuit breakers, weekly loss brake
- `research.py` — Step 4: candidate discovery and LangGraph research + scorecard
- `decide.py` — Step 5: deterministic levels/sizing, 14-rule gate, order queueing
- `publish.py` — Step 6: watchlist/report/metrics persistence and post-close Slack digest

See `docs/03-daily-flow.md` for full details.
