-- Additive migration 008: Deterministic screening over full EQ-series Bhavcopy.
-- Safe to run multiple times (idempotent). Never drops or rewrites existing tables.

-- 1. Full EQ-series EOD bar store (separate from Nifty-500 bhavcopy_bars)
CREATE TABLE IF NOT EXISTS eod_bars (
    symbol TEXT NOT NULL,
    date DATE NOT NULL,
    series TEXT NOT NULL,
    open NUMERIC(14, 4) NOT NULL,
    high NUMERIC(14, 4) NOT NULL,
    low NUMERIC(14, 4) NOT NULL,
    close NUMERIC(14, 4) NOT NULL,
    prev_close NUMERIC(14, 4),
    volume BIGINT NOT NULL DEFAULT 0,
    traded_value NUMERIC(20, 4) NOT NULL DEFAULT 0,
    delivery_pct NUMERIC(8, 4),
    isin TEXT,
    PRIMARY KEY (symbol, date)
);

CREATE INDEX IF NOT EXISTS idx_eod_bars_date
    ON eod_bars(date DESC);

-- 2. Detected corporate action (split/bonus) events for eod_bars
CREATE TABLE IF NOT EXISTS corporate_action_events (
    symbol TEXT NOT NULL,
    date DATE NOT NULL,
    factor NUMERIC(12, 6) NOT NULL,
    stored_prev_close NUMERIC(14, 4),
    bhavcopy_prev_close NUMERIC(14, 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol, date)
);

-- 3. Deterministic screen results (only symbols reaching at least setup stage)
CREATE TABLE IF NOT EXISTS screen_results (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    stage_reached TEXT NOT NULL,
    setups JSONB NOT NULL DEFAULT '[]'::jsonb,
    features JSONB NOT NULL DEFAULT '{}'::jsonb,
    levels JSONB NOT NULL DEFAULT '{}'::jsonb,
    gate_results JSONB NOT NULL DEFAULT '{}'::jsonb,
    rank INTEGER,
    selected BOOLEAN NOT NULL DEFAULT FALSE,
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_screen_results_instance_date_symbol UNIQUE (instance_id, date, symbol)
);

CREATE INDEX IF NOT EXISTS idx_screen_results_instance_date
    ON screen_results(instance_id, date);

-- 4. Additive nullable funnel columns on run_funnel
ALTER TABLE run_funnel
    ADD COLUMN IF NOT EXISTS screen_mode TEXT,
    ADD COLUMN IF NOT EXISTS universe_total INTEGER,
    ADD COLUMN IF NOT EXISTS eligible_count INTEGER,
    ADD COLUMN IF NOT EXISTS setup_qualified_count INTEGER,
    ADD COLUMN IF NOT EXISTS passed_g6_count INTEGER,
    ADD COLUMN IF NOT EXISTS passed_g7_count INTEGER,
    ADD COLUMN IF NOT EXISTS passed_external_count INTEGER,
    ADD COLUMN IF NOT EXISTS selected_count INTEGER;
