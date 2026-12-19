# 06 · Slack Alerts

> Answers: Every alert kind, severity, emitter, dedupe key, and operator action.  
> Verified against commit: `f98ba35` (Phase 3)

All alerts are deterministic Block Kit messages prefixed with `PAPER · <date> · [<SEVERITY>] <KIND>`. Missing `SLACK_WEBHOOK_URL` is a logged no-op. If >8 individual alerts fire in one run, the first 5 are sent and the rest are rolled up into `ROLLUP_ALERTS`.

## Alert Catalogue

| Kind | Severity | Trigger | Emitted From | Dedupe Key | Operator Action |
| --- | --- | --- | --- | --- | --- |
| `FILL_BUY` | ACTION | Queued order filled at open | `steps/settle_orders.py` | `{inst}:FILL_BUY:{date}:{sym}` | Verify levels on `/stock/{sym}` |
| `ORDER_EXPIRED` | INFO | Queued order cancelled (gap / no data) | `steps/settle_orders.py` | `{inst}:ORDER_EXPIRED:{date}:{sym}` | None; order skipped safely |
| `STOP_HIT` | ACTION | Position hit stop-loss or gapped below | `steps/exits_step.py` | `{inst}:STOP_HIT:{date}:{sym}` | Review exit & 3-day cooldown |
| `TARGET_HIT` | ACTION | Position hit Target 1 | `steps/exits_step.py` | `{inst}:TARGET_HIT:{date}:{sym}` | None; full exit recorded |
| `TIME_EXIT` | ACTION | Position reached horizon limit | `steps/exits_step.py` | `{inst}:TIME_EXIT:{date}:{sym}` | None; closed at close |
| `CIRCUIT_BREAKER` | URGENT | Drawdown/concentration/sector breaker tripped | `steps/mark.py` | `{inst}:CIRCUIT_BREAKER:{date}:PORTFOLIO` | Entries blocked until resolved |
| `WEEKLY_LOSS_BRAKE` | URGENT | Weekly loss exceeded 3% of NAV | `steps/mark.py` | `{inst}:WEEKLY_LOSS_BRAKE:{date}:PORTFOLIO` | Entries paused until Monday |
| `DATA_STALE` | URGENT | Reference bar missing for `trade_date` | `steps/preflight.py` | `{inst}:DATA_STALE:{date}:PORTFOLIO` | Check yfinance; rerun once fresh |
| `GATE_DATA_UNKNOWN` | URGENT | >30% of gated candidates have any `UNKNOWN` gate | `orchestration/runner.py` | `{inst}:GATE_DATA_UNKNOWN:{date}:PORTFOLIO` | Inspect failing lookup (ASM/GSM, calendar, etc.) |
| `UNIVERSE_DEGRADED` | URGENT | Trade-date Bhavcopy missing or eligible universe <70% of 20D median | `orchestration/runner.py` | `{inst}:UNIVERSE_DEGRADED:{date}:PORTFOLIO` | Inspect Bhavcopy feed; exits still ran |
| `DIGEST_POST_CLOSE` | INFO | End of 18:15 IST post-close run | `steps/publish.py` | `{inst}:DIGEST_POST_CLOSE:{date}:PORTFOLIO` | Review NAV, near-stop names & daily funnel line |
| `DIGEST_PRE_MARKET` | INFO | 08:23 IST pre-market digest | `pre_market.py` | `{inst}:DIGEST_PRE_MARKET:{date}:PORTFOLIO` | Review queued orders for open |
| `WEEKLY_REVIEW` | INFO | Saturday 10:13 IST diagnostic review | `weekly_review.py` | `{inst}:WEEKLY_REVIEW:{date}:PORTFOLIO` | Verdict, funnel, top 3 findings, NAV vs Nifty, evaluation clock; check `/review` |
| `RUN_FAILED` | URGENT | Job error or >5 missed days | `daily_run.py`, `pre_market.py`, `weekly_review.py`, `runner.py` | `{inst}:RUN_FAILED:{date}:PORTFOLIO` | Inspect `/logs` or Actions logs |
| `ROLLUP_ALERTS` | INFO | >8 alerts in one batch | `alerts/slack.py` | `{inst}:ROLLUP_ALERTS:{date}:PORTFOLIO` | Inspect `/alerts` or Portfolio |
| `TEST_ALERT` | INFO | Manual test button / API | `alerts/slack.py` | `{inst}:TEST_ALERT:{date}:PORTFOLIO` | Confirms webhook connectivity |

## Where in code
- [slack.py](file:///Users/macbookair/Documents/projects/quants/trader/alerts/slack.py)
