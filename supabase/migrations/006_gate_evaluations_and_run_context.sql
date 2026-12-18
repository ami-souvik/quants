-- Additive migration 006: Per-gate structured evaluations, run context, and analytical views.
-- Safe to run multiple times (idempotent). Never drops or rewrites existing tables.

CREATE TABLE IF NOT EXISTS gate_evaluations (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    gate_id TEXT NOT NULL,
    gate_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('PASS', 'FAIL', 'UNKNOWN')),
    observed JSONB NOT NULL DEFAULT '{}'::jsonb,
    threshold JSONB NOT NULL DEFAULT '{}'::jsonb,
    inputs JSONB NOT NULL DEFAULT '{}'::jsonb,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_gate_eval_instance_date_symbol_gate UNIQUE (instance_id, date, symbol, gate_id)
);

CREATE INDEX IF NOT EXISTS idx_gate_evaluations_instance_date
    ON gate_evaluations(instance_id, date);

CREATE TABLE IF NOT EXISTS run_context (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    git_sha TEXT NOT NULL DEFAULT '',
    agent_models JSONB NOT NULL DEFAULT '{}'::jsonb,
    effective_rules JSONB NOT NULL DEFAULT '{}'::jsonb,
    funnel JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_run_context_instance_date UNIQUE (instance_id, date)
);

CREATE INDEX IF NOT EXISTS idx_run_context_instance_date
    ON run_context(instance_id, date);

CREATE OR REPLACE VIEW v_gate_failures_7d AS
SELECT
    instance_id,
    gate_id,
    MAX(gate_name) AS gate_name,
    COUNT(*) FILTER (WHERE status = 'FAIL') AS fail_count,
    COUNT(*) FILTER (WHERE status = 'UNKNOWN') AS unknown_count,
    COUNT(DISTINCT symbol) FILTER (WHERE status IN ('FAIL', 'UNKNOWN')) AS distinct_symbols,
    COUNT(DISTINCT symbol) FILTER (WHERE status = 'FAIL') AS distinct_fail_symbols,
    COUNT(DISTINCT symbol) FILTER (WHERE status = 'UNKNOWN') AS distinct_unknown_symbols
FROM gate_evaluations
WHERE date >= (CURRENT_DATE - INTERVAL '7 days')
GROUP BY instance_id, gate_id
ORDER BY instance_id, gate_id;

CREATE OR REPLACE VIEW v_g6_detail AS
SELECT
    instance_id,
    date,
    symbol,
    status,
    observed->>'target_method' AS target_method,
    NULLIF(observed->>'gross_rr', '')::numeric AS gross_rr,
    NULLIF(observed->>'net_rr', '')::numeric AS net_rr,
    NULLIF(observed->>'stop_pct', '')::numeric AS stop_pct,
    reason
FROM gate_evaluations
WHERE gate_id = 'G6'
ORDER BY date DESC, symbol;
