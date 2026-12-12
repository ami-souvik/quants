-- Additive migration 003: Autopilot v1 schema (profile, watchlist, research, gate, orders, exits, alerts, review, instance_id)
-- Safe to run multiple times (idempotent). Never drops or rewrites existing tables.

-- 1. Add instance_id to all existing tables
ALTER TABLE positions ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE decisions ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE trades ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE nav_history ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE portfolio_metrics ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE daily_reports ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';
ALTER TABLE daily_logs ADD COLUMN IF NOT EXISTS instance_id TEXT NOT NULL DEFAULT 'main';

CREATE INDEX IF NOT EXISTS idx_positions_instance ON positions(instance_id);
CREATE INDEX IF NOT EXISTS idx_decisions_instance ON decisions(instance_id);
CREATE INDEX IF NOT EXISTS idx_trades_instance ON trades(instance_id);
CREATE INDEX IF NOT EXISTS idx_nav_history_instance ON nav_history(instance_id);
CREATE INDEX IF NOT EXISTS idx_portfolio_metrics_instance ON portfolio_metrics(instance_id);
CREATE INDEX IF NOT EXISTS idx_daily_reports_instance ON daily_reports(instance_id);
CREATE INDEX IF NOT EXISTS idx_daily_logs_instance ON daily_logs(instance_id);

-- 2. Alter positions for exit tracking and status
ALTER TABLE positions
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'OPEN',
    ADD COLUMN IF NOT EXISTS exit_reason TEXT,
    ADD COLUMN IF NOT EXISTS entry_fill_date DATE,
    ADD COLUMN IF NOT EXISTS exit_date DATE,
    ADD COLUMN IF NOT EXISTS exit_price NUMERIC(12, 4),
    ADD COLUMN IF NOT EXISTS realised_pnl_inr NUMERIC(14, 4),
    ADD COLUMN IF NOT EXISTS r_multiple NUMERIC(8, 4);

-- 3. Alter trades for execution reason
ALTER TABLE trades
    ADD COLUMN IF NOT EXISTS reason TEXT NOT NULL DEFAULT 'ENTRY';

-- 4. Investor profile (one row per instance)
CREATE TABLE IF NOT EXISTS profile (
    instance_id TEXT PRIMARY KEY DEFAULT 'main',
    horizon TEXT NOT NULL DEFAULT 'swing', -- 'swing' | 'positional' | 'long_term'
    risk_pct NUMERIC(6, 4) NOT NULL DEFAULT 0.01, -- e.g. 0.005, 0.01, 0.02
    max_positions INTEGER NOT NULL DEFAULT 5, -- 3 | 5 | 8
    capital_inr NUMERIC(14, 4) NOT NULL DEFAULT 1000000.0,
    autopilot_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    slack_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Daily dynamic watchlist candidates
CREATE TABLE IF NOT EXISTS watchlist_entries (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    sector TEXT NOT NULL DEFAULT '',
    trigger TEXT NOT NULL DEFAULT '',
    watch_out TEXT NOT NULL DEFAULT '',
    already_ran BOOLEAN NOT NULL DEFAULT FALSE,
    score NUMERIC(5, 2) NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT 'Avoid for now',
    status TEXT NOT NULL DEFAULT 'SKIPPED', -- 'QUEUED' | 'TAKEN' | 'SKIPPED' | 'EXPIRED'
    skip_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_watchlist_instance_date_symbol UNIQUE (instance_id, date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_watchlist_date ON watchlist_entries(instance_id, date);

-- 6. Full research reports per stock per day
CREATE TABLE IF NOT EXISTS research_reports (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    thesis JSONB NOT NULL DEFAULT '[]'::jsonb,
    risks JSONB NOT NULL DEFAULT '[]'::jsonb,
    scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    levels JSONB NOT NULL DEFAULT '{}'::jsonb,
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_agents JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_research_instance_date_symbol UNIQUE (instance_id, date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_research_date_symbol ON research_reports(instance_id, date, symbol);

-- 7. Autopilot gate results per decision
CREATE TABLE IF NOT EXISTS gate_results (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcome TEXT NOT NULL DEFAULT 'SKIPPED', -- 'QUEUED' | 'SKIPPED'
    failing_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_gate_instance_date_symbol UNIQUE (instance_id, date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_gate_date_symbol ON gate_results(instance_id, date, symbol);

-- 8. Pending orders queued for next session open
CREATE TABLE IF NOT EXISTS pending_orders (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_date DATE NOT NULL,
    symbol TEXT NOT NULL,
    qty INTEGER NOT NULL,
    entry_low NUMERIC(12, 4) NOT NULL,
    entry_high NUMERIC(12, 4) NOT NULL,
    stop NUMERIC(12, 4) NOT NULL,
    target1 NUMERIC(12, 4) NOT NULL,
    target2 NUMERIC(12, 4) NOT NULL DEFAULT 0,
    horizon_days INTEGER NOT NULL DEFAULT 5,
    sector TEXT NOT NULL DEFAULT '',
    kill_conditions JSONB NOT NULL DEFAULT '[]'::jsonb,
    thesis_summary TEXT NOT NULL DEFAULT '',
    score NUMERIC(5, 2) NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'QUEUED', -- 'QUEUED' | 'FILLED' | 'EXPIRED' | 'CANCELLED'
    expiry_reason TEXT,
    filled_date DATE,
    filled_price NUMERIC(12, 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_pending_instance_date_symbol UNIQUE (instance_id, created_date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_pending_orders_status ON pending_orders(instance_id, status);

-- 9. Slack alert log & idempotency
CREATE TABLE IF NOT EXISTS alerts (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    kind TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'INFO', -- 'INFO' | 'ACTION' | 'URGENT'
    dedupe_key TEXT UNIQUE NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    delivered BOOLEAN NOT NULL DEFAULT FALSE,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(instance_id, created_at DESC);

-- 10. Weekly review lessons
CREATE TABLE IF NOT EXISTS lessons (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    week_start DATE NOT NULL,
    text TEXT NOT NULL,
    supporting_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_lessons_week ON lessons(instance_id, week_start DESC);

-- 11. Proposed rule changes from weekly review
CREATE TABLE IF NOT EXISTS rule_proposals (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    key TEXT NOT NULL,
    current_value TEXT NOT NULL,
    proposed_value TEXT NOT NULL,
    rationale TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING', -- 'PENDING' | 'APPROVED' | 'REJECTED'
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_rule_proposals_status ON rule_proposals(instance_id, status);

-- 12. Approved rule overrides (whitelisted keys only)
CREATE TABLE IF NOT EXISTS rule_overrides (
    instance_id TEXT NOT NULL DEFAULT 'main',
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (instance_id, key)
);
