# 09 · Python Modules

> Answers: What each package in `trader/` owns, its entry points, and its tests.  
> Verified against commit: `b6a09d8` (Phase 2)

| Package | Purpose | Key Entry Points / Functions | Covered By |
| --- | --- | --- | --- |
| `trader/ledger` | Paper ledger, cost model, circuit breakers, deterministic exits | `PaperTradingLedger.fill_pending_order`, `calculate_nav`, `evaluate_exit_bars`, `execute_exit` | `test_ledger.py`, `test_cost_model.py`, `test_engine_ws1_ws2_ws3.py` |
| `trader/levels` | Deterministic entry zone, ATR/swing stop, Target 1/2, risk-rule sizing | `compute_levels_and_size`, `compute_atr` | `test_engine_ws1_ws2_ws3.py` |
| `trader/autopilot` | 14-rule entry gate and slot/sector ranking | `evaluate_autopilot_gate`, `rank_and_select_candidates` | `test_discovery_scorecard_gate.py` |
| `trader/discovery` | NSE 500 metadata, candidate scanner, holiday & event calendars | `get_ticker_meta`, `scan_candidates`, `is_nse_holiday`, `check_corporate_events` | `test_discovery_scorecard_gate.py` |
| `trader/agents` | News, Technical, Fundamentals, Bull/Bear, Scorecard, Portfolio Manager | `ScorecardAgent`, `PortfolioManagerAgent` | `test_agents.py`, `test_discovery_scorecard_gate.py` |
| `trader/orchestration` | Post-close orchestrator, LangGraph research graph, Steps 0–6 | `run_daily`, `build_ticker_graph`, `steps/*` | `test_quarantine_and_steps.py`, `test_runner_e2e.py` |
| `trader/alerts` | Deterministic Slack Block Kit formatter, dedupe, roll-up | `build_message`, `send`, `send_batch`, `send_test_message` | `test_alerts_and_drills.py` |
| `trader/storage` | Supabase/Postgres persistence & daily report builder | `postgres.*`, `build_report`, `persist_report` | `test_postgres_storage.py` |
| `trader/ingestion` | yfinance OHLCV, RSS news, FII/DII flows, corporate actions, ASM/GSM restrictions | `fetch_eod_ohlcv`, `fetch_news_for_ticker`, `check_restriction_status` | `test_ingestion.py`, `test_runner_e2e.py` |
| `trader/nse` | Resilient NSE India HTTP client with cookie warm-up, timeouts, and retries | `NSEClient`, `get_nse_client` | `test_nse_client.py` |
| `trader/metrics` | Sharpe, Sortino, drawdown, Nifty 50 TRI benchmark | `calculate_sharpe`, `compute_nifty_tri_benchmark` | `test_ledger.py` |
| `trader/review` | Weekly diagnostic review modules A–K, findings engine, renderer, optional narrative, lessons & proposals | `funnel.py`, `blockers.py`, `sensitivity.py`, `near_misses.py`, `agents.py`, `scanner_health.py`, `regime.py`, `portfolio.py`, `config_diff.py`, `findings.py`, `renderer.py`, `analyzer.py` | `test_review_and_isolation.py`, `test_weekly_review_v2.py` |
| `trader/config` | Env settings, profile/effective rules, NSE 500 CSV | `get_settings`, `get_effective_rules`, `nse500.csv` | `test_engine_ws1_ws2_ws3.py` |

## Where in code
- [trader/](file:///Users/macbookair/Documents/projects/quants/trader)
