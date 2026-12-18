-- Additive migration 007: Weekly review diagnostics (run_funnel, structured gate values/levels,
-- idempotent lessons/rule_proposals, weekly_reports).
-- Safe to run multiple times (idempotent). Never drops or rewrites existing tables.

-- 1. Daily pipeline funnel telemetry (one row per instance and run date)
CREATE TABLE IF NOT EXISTS run_funnel (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    run_date DATE NOT NULL,
    universe_symbols_with_bars INTEGER,
    bars_coverage_pct NUMERIC(6, 2),
    bhavcopy_source TEXT,
    scan_candidates INTEGER,
    scan_trigger_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    researched INTEGER,
    research_failed INTEGER,
    skipped_budget INTEGER,
    pm_buy INTEGER,
    pm_hold INTEGER,
    pm_other INTEGER,
    llm_fallback_count INTEGER,
    gate_evaluated INTEGER,
    gate_passed INTEGER,
    queued INTEGER,
    orders_filled INTEGER,
    orders_expired INTEGER,
    exits_by_reason JSONB NOT NULL DEFAULT '{}'::jsonb,
    llm_cost_usd NUMERIC(12, 6),
    duration_seconds NUMERIC(10, 2),
    data_flags JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_run_funnel_instance_date UNIQUE (instance_id, run_date)
);

CREATE INDEX IF NOT EXISTS idx_run_funnel_instance_date
    ON run_funnel(instance_id, run_date DESC);

-- 2. Structured gate values, causes, and levels on gate_results (additive)
ALTER TABLE gate_results
    ADD COLUMN IF NOT EXISTS levels JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS structured_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS rule_causes JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 3. Optional numeric value/threshold and cause classification on gate_evaluations (additive)
ALTER TABLE gate_evaluations
    ADD COLUMN IF NOT EXISTS value NUMERIC,
    ADD COLUMN IF NOT EXISTS threshold_num NUMERIC,
    ADD COLUMN IF NOT EXISTS cause TEXT;

-- 4. Idempotency columns on lessons and rule_proposals (additive)
ALTER TABLE lessons
    ADD COLUMN IF NOT EXISTS lesson_hash TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE UNIQUE INDEX IF NOT EXISTS idx_lessons_instance_week_hash
    ON lessons(instance_id, week_start, lesson_hash)
    WHERE lesson_hash IS NOT NULL;

ALTER TABLE rule_proposals
    ADD COLUMN IF NOT EXISTS week_start DATE,
    ADD COLUMN IF NOT EXISTS proposal_hash TEXT,
    ADD COLUMN IF NOT EXISTS evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE UNIQUE INDEX IF NOT EXISTS idx_rule_proposals_instance_week_hash
    ON rule_proposals(instance_id, week_start, proposal_hash)
    WHERE week_start IS NOT NULL AND proposal_hash IS NOT NULL;

-- 5. Weekly diagnostic report snapshot (one row per instance and week_start)
CREATE TABLE IF NOT EXISTS weekly_reports (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    week_start DATE NOT NULL,
    week_end DATE NOT NULL,
    version TEXT NOT NULL DEFAULT '2.0',
    status TEXT NOT NULL DEFAULT 'COMPLETE',
    stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    funnel JSONB NOT NULL DEFAULT '{}'::jsonb,
    blockers JSONB NOT NULL DEFAULT '{}'::jsonb,
    sensitivity JSONB NOT NULL DEFAULT '{}'::jsonb,
    near_misses JSONB NOT NULL DEFAULT '{}'::jsonb,
    agents JSONB NOT NULL DEFAULT '{}'::jsonb,
    data_health JSONB NOT NULL DEFAULT '{}'::jsonb,
    performance JSONB NOT NULL DEFAULT '{}'::jsonb,
    config_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    config_diff JSONB NOT NULL DEFAULT '{}'::jsonb,
    regime JSONB NOT NULL DEFAULT '{}'::jsonb,
    findings JSONB NOT NULL DEFAULT '[]'::jsonb,
    narrative JSONB,
    report_md TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_weekly_reports_instance_week UNIQUE (instance_id, week_start)
);

CREATE INDEX IF NOT EXISTS idx_weekly_reports_instance_week
    ON weekly_reports(instance_id, week_start DESC);
