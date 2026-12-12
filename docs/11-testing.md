# 11 · Testing

> Answers: How to run unit, property, e2e fixture, source-scan, and docs-sync tests.  
> Verified against commit: `e433379` (Phase 5)

All Python tests run offline with no network, no live LLM, and no live Postgres required.

## Commands
```bash
# Python backend suite
.venv/bin/pytest -q

# Ruff lint
.venv/bin/ruff check .

# Dashboard checks
cd dashboard && npm run type-check && npm run lint && npm run build
```

## Test Layers
- **Engine, levels, profile (`test_engine_ws1_ws2_ws3.py`)**: Open fills, gap cancels, stop/target/time exits, rupee-exact replay.
- **Discovery, scorecard, gate (`test_discovery_scorecard_gate.py`)**: Scanner, calendar fail-closed, weighted scorecard, all 14 gate rules `G1`–`G14`, slot ranking.
- **Steps 0–3 & quarantine (`test_quarantine_and_steps.py`)**: Step unit tests, `DATA_STALE`, guarded order transitions, source scan banning `simulate_fill` in `orchestration/`.
- **End-to-end & `IS_MOCK` (`test_runner_e2e.py`)**: Full 6-step `run_daily` run and offline `IS_MOCK=true` verification.
- **Alerts & drills (`test_alerts_and_drills.py`)**: All alert kinds, dedupe, roll-up, holiday filter, failure resilience, emitter map.
- **Review & isolation (`test_review_and_isolation.py`)**: Closed-trade stats, lessons, whitelisted proposals, `INSTANCE_ID`.
- **Docs sync (`test_docs_in_sync.py`)**: Verifies links, alert kinds, gate rules, env vars, migrations, and retired-infra mentions.

See [MOCK_E2E_GUIDE.md](MOCK_E2E_GUIDE.md) to run the full flow against a local/Supabase Postgres using `IS_MOCK=true`.
