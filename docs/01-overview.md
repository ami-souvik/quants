# 01 · Overview

> Answers: What this system is, its core principles, safety rails, and non-goals.  
> Verified against commit: `e433379` (Phase 5)

## Core Principles
1. **Paper-only**: `PAPER_TRADING_MODE=true` is enforced at every entry point (`daily_run.py`, `pre_market.py`, `weekly_review.py`). Broker order APIs are never imported or called.
2. **Code does money, LLMs propose**: Entry zones, stops, targets, share counts, 14-rule gate checks, next-open fills, exits, NAV, and Slack alerts are deterministic Python. Language models only produce research theses, 1–5 dimension scores, and advisory weekly lessons.
3. **Fail closed**: Missing market bars (`DATA_STALE`), unreadable event calendars (`G10`), or unreachable NSE ASM/GSM restriction lists (`G3`) block new entries.
4. **Profile first**: Horizon, risk per trade, and max open positions come from the owner's saved profile (`profile` table).

## Non-Goals (v1)
- No real-money execution or intraday (`MIS`) trading (all trades are `CNC` delivery).
- No partial exits (Target 1 is a full exit; Target 2 is informational).
- No automatic rule/prompt self-modification (weekly review writes proposals only; whitelisted overrides require explicit approval).

## Where in code
- [daily_run.py](file:///Users/macbookair/Documents/projects/quants/trader/daily_run.py)
- [rules.py](file:///Users/macbookair/Documents/projects/quants/trader/config/rules.py)
