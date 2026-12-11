-- Additive migration 002: store precomputed portfolio metrics & benchmark series
-- so the Next.js dashboard reads directly from Postgres without recalculating.

ALTER TABLE nav_history
    ADD COLUMN IF NOT EXISTS nifty50_close NUMERIC(12, 4) DEFAULT 0,
    ADD COLUMN IF NOT EXISTS nifty50_daily_return_pct NUMERIC(8, 4) DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_llm_cost_usd_today NUMERIC(10, 6) DEFAULT 0;

CREATE TABLE IF NOT EXISTS portfolio_metrics (
    run_date DATE PRIMARY KEY,
    initial_capital_inr NUMERIC(14, 4) NOT NULL DEFAULT 1000000,
    sharpe NUMERIC(10, 4) NOT NULL DEFAULT 0,
    sortino NUMERIC(10, 4) NOT NULL DEFAULT 0,
    max_drawdown_pct NUMERIC(8, 4) NOT NULL DEFAULT 0,
    current_drawdown_pct NUMERIC(8, 4) NOT NULL DEFAULT 0,
    win_rate NUMERIC(8, 4) NOT NULL DEFAULT 0,
    profit_factor NUMERIC(10, 4) NOT NULL DEFAULT 0,
    avg_win_loss_ratio NUMERIC(10, 4) NOT NULL DEFAULT 0,
    total_trades INTEGER NOT NULL DEFAULT 0,
    total_llm_cost_usd NUMERIC(10, 6) NOT NULL DEFAULT 0,
    days_running INTEGER NOT NULL DEFAULT 0,
    benchmark_comparison JSONB NOT NULL DEFAULT '{}'::jsonb,
    agent_hit_rates JSONB NOT NULL DEFAULT '[]'::jsonb,
    agent_cost_breakdown JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
