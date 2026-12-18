# 13 · Weekly Diagnostic Review

> Answers: How to read every section of the Saturday 10:13 IST weekly review report, especially on zero-trade weeks.  
> Verified against commit: `16c31bb` + Weekly Review v2

`python -m trader.weekly_review` runs every **Saturday at 10:13 IST** (`43 4 * * 6` UTC in `.github/workflows/weekly_review.yml`, `13 10 * * 6` in `dashboard/vercel.json`). Every number, count, return, threshold, and finding is computed by **deterministic Python** (`trader/review/`). An optional LLM plain-language summary is strictly **off by default** (`WEEKLY_REVIEW_LLM_NARRATIVE=false`).

## CLI Usage

```bash
# Normal run (writes weekly_reports, lessons, rule_proposals, sends Slack)
python -m trader.weekly_review

# Dry run (prints Markdown + JSON without touching Postgres or Slack)
python -m trader.weekly_review --dry-run

# Backfill or inspect a specific week ending date
python -m trader.weekly_review --week-ending 2026-12-19 --dry-run

# Offline mock week dry-run
IS_MOCK=true python -m trader.weekly_review --dry-run
```

## Report Sections (A–K)

| Section | Module | What It Answers |
| --- | --- | --- |
| **A. Funnel** | `trader/review/funnel.py` | Scanned → candidates → researched → PM BUY → passed score → gate evaluated → passed → queued → filled → expired → closed, with stage conversions and biggest drop. Falls back cleanly to best-effort backfill if `run_funnel` was not recorded before migration `007`. |
| **B. Blockers** | `trader/review/blockers.py` | Failures per rule, share of evaluations, sole blockers, top pairs, **data vs strategy** split (`UNKNOWN`/unreadable/stale vs strategy strictness), and WoW delta. |
| **C. Sensitivity** | `trader/review/sensitivity.py` | Value distributions (`min/p10/median/p90/max`) and counterfactual pass counts (`pass_rule` / `pass_all`) for `G3`, `G6`, `G7`, `G8` across threshold steps. Information only — never modifies rules. |
| **D. Near-Misses** | `trader/review/near_misses.py` | Replays skipped candidates failing ≤2 rules using next-open gap logic and `evaluate_exit_bars` on future-only `bhavcopy_bars`. Always labelled **counterfactual, not real P&L**. Greyed out as *"too few to act on"* below `n = 20`. |
| **E. Agent Behaviour** | `trader/review/agents.py` | PM vote mix (`BUY`/`HOLD`/other), 3-sample agreement, analyst signals, debate winners, scorecard distributions, count within `±0.25` of `MIN_SCORE`, fallback/schema-error rate, and LLM cost per day/candidate. |
| **F. Scanner Quality** | `trader/review/scanner_health.py` | Trigger mix (breakout vs volume surge), `already_ran` share, repeat symbols across days, sector concentration, avg delivery %, gate reach share. |
| **G. Data & Infra Health** | `trader/review/scanner_health.py` | Per-day bars coverage vs 492-symbol minimum, Bhavcopy source (`primary`/`udiff`/`yfinance_fallback`/`mock`), `DATA_STALE` events, ASM/GSM & calendar `UNKNOWN` counts, duration, missed expected trading days, alerts sent/failed. |
| **H. Market Regime** | `trader/review/regime.py` | Nifty vs 20D/50D SMA, % universe above 50D SMA, % at 20D high, median volume ratio. Explains signal scarcity; never changes trading behaviour. |
| **I. Portfolio & Performance** | `trader/review/portfolio.py` | Closed-trade stats, NAV vs Nifty 50 (week & since start), max drawdown, cash idle %, open positions, exits by reason, costs paid. States plainly when zero trades occurred. |
| **J. Evaluation Clock** | `trader/review/portfolio.py` | Closed trades vs 50, trading days vs 60, trailing 4-week pace, projected date to 50 trades (or `"not estimable"` at zero pace). |
| **K. Config Snapshot & Diff** | `trader/review/config_diff.py` | Non-secret effective rules, limits, models, budget, schedule, git SHA, and diff against the previous week. |

## Worked Zero-Trade Week Example

```text
Verdict: 0 trades · biggest drop: gate_passed · top blocker G6, strategy-caused

Findings:
- [WARN] ZERO_ACTIVITY — Zero trades this week — primary cause: all blocked at gate
  Evidence: 4 candidates evaluated at gate, 0 passed. Top blockers: G6 (4/4, strategy-caused), G8 (2/4, strategy-caused).
  Next: Fix any data-caused blockers first; otherwise inspect sensitivity and near-miss cohorts.
- [WARN] RULE_DOMINANCE — G6 (Net R:R >= min) dominates blocks (100%)
  Evidence: 4/4 evaluations failed G6 (sole blocker: 2, 0 data / 4 strategy). Value dist: min=1.2, med=1.5, max=1.8.

Portfolio: Zero trades taken; NAV equals starting capital (₹10,00,000) while Nifty 50 moved +0.50% this week.
Evaluation clock: 0/50 trades, 5/60 days, projected: not estimable.
```

How to act on it:
1. If `DATA_BLOCKED` is `URGENT` (>20% data-caused failures), fix the upstream feed in **Engineering Action Items** — do **not** touch strategy thresholds.
2. If blocks are strategy-caused, inspect **Sensitivity** and **Near-Misses**. Wait for `n >= 30` near-misses (or `>= 20` closed trades) before approving any whitelisted override (`MIN_RR`, `MIN_SCORE`, `EVENT_WINDOW_DAYS`, `STOP_METHOD`).
3. Remember: approving any override **resets the frozen-config evaluation clock**.

## Where in code
- [weekly_review.py](file:///Users/macbookair/Documents/projects/quants/trader/weekly_review.py)
- [trader/review/](file:///Users/macbookair/Documents/projects/quants/trader/review)
- [007_weekly_review_diagnostics.sql](file:///Users/macbookair/Documents/projects/quants/supabase/migrations/007_weekly_review_diagnostics.sql)
- [review/page.tsx](file:///Users/macbookair/Documents/projects/quants/dashboard/app/review/page.tsx)
