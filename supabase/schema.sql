-- ==============================================================================
-- Supabase / PostgreSQL Schema for NSE Agentic Paper Trader & Better Auth
-- ==============================================================================

-- 1. POSITIONS (Current open and closed paper trading positions)
CREATE TABLE IF NOT EXISTS positions (
    ticker TEXT PRIMARY KEY,
    qty INTEGER NOT NULL DEFAULT 0,
    avg_price NUMERIC(12, 4) NOT NULL DEFAULT 0,
    days_held INTEGER NOT NULL DEFAULT 0,
    current_price NUMERIC(12, 4),
    unrealized_pnl_inr NUMERIC(12, 4) DEFAULT 0,
    unrealized_pnl_pct NUMERIC(8, 4) DEFAULT 0,
    stop_loss_price NUMERIC(12, 4) NOT NULL DEFAULT 0,
    target_price NUMERIC(12, 4) NOT NULL DEFAULT 0,
    kill_conditions JSONB DEFAULT '[]'::jsonb,
    entry_date DATE NOT NULL,
    horizon_days INTEGER NOT NULL DEFAULT 5,
    sector TEXT NOT NULL DEFAULT '',
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'OPEN',
    exit_reason TEXT,
    entry_fill_date DATE,
    exit_date DATE,
    exit_price NUMERIC(12, 4),
    realised_pnl_inr NUMERIC(14, 4),
    r_multiple NUMERIC(8, 4),
    instance_id TEXT NOT NULL DEFAULT 'main',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. DECISIONS (Per-agent debate and trade signals for each ticker & date)
CREATE TABLE IF NOT EXISTS decisions (
    id BIGSERIAL PRIMARY KEY,
    date DATE NOT NULL,
    ticker TEXT NOT NULL,
    agent TEXT NOT NULL,
    model TEXT,
    decision_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_date_ticker_agent UNIQUE (date, ticker, agent)
);
CREATE INDEX IF NOT EXISTS idx_decisions_date ON decisions(date);
CREATE INDEX IF NOT EXISTS idx_decisions_ticker ON decisions(ticker);

-- 3. TRADES (Simulated fills, slippage, and brokerage cost breakdown)
CREATE TABLE IF NOT EXISTS trades (
    id BIGSERIAL PRIMARY KEY,
    trade_id TEXT UNIQUE NOT NULL,
    date DATE NOT NULL,
    ticker TEXT NOT NULL,
    side TEXT NOT NULL, -- 'BUY' | 'SELL'
    qty INTEGER NOT NULL,
    price NUMERIC(12, 4) NOT NULL,
    trade_value_inr NUMERIC(14, 4) NOT NULL,
    cost_inr NUMERIC(10, 4) NOT NULL DEFAULT 0,
    cost_bps NUMERIC(8, 4) NOT NULL DEFAULT 0,
    slippage_bps NUMERIC(8, 4) NOT NULL DEFAULT 0,
    charges_breakdown JSONB DEFAULT '{}'::jsonb,
    reason TEXT NOT NULL DEFAULT 'ENTRY',
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_trades_date ON trades(date);

-- 4. NAV HISTORY (Daily portfolio NAV, cash, drawdown snapshots)
CREATE TABLE IF NOT EXISTS nav_history (
    date DATE PRIMARY KEY,
    nav_inr NUMERIC(14, 4) NOT NULL,
    cash_inr NUMERIC(14, 4) NOT NULL,
    equity_value_inr NUMERIC(14, 4) NOT NULL,
    daily_return_pct NUMERIC(8, 4) DEFAULT 0,
    cumulative_return_pct NUMERIC(8, 4) DEFAULT 0,
    drawdown_pct NUMERIC(8, 4) DEFAULT 0,
    open_positions INTEGER DEFAULT 0,
    nifty50_close NUMERIC(12, 4) DEFAULT 0,
    nifty50_daily_return_pct NUMERIC(8, 4) DEFAULT 0,
    total_llm_cost_usd_today NUMERIC(10, 6) DEFAULT 0,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_nav_history_date ON nav_history(date ASC);

-- 4b. PORTFOLIO METRICS (Precomputed Sharpe, Sortino, drawdown, benchmarks, agent stats)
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
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. DAILY REPORTS (Comprehensive end-of-day run reports & agent outputs)
CREATE TABLE IF NOT EXISTS daily_reports (
    run_date DATE PRIMARY KEY,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    duration_seconds NUMERIC(8, 2) DEFAULT 0,
    macro JSONB DEFAULT '{}'::jsonb,
    summary JSONB DEFAULT '{}'::jsonb,
    run_errors JSONB DEFAULT '[]'::jsonb,
    tickers JSONB DEFAULT '[]'::jsonb,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. DAILY LOGS (Structured log session lines for web dashboard log viewer)
CREATE TABLE IF NOT EXISTS daily_logs (
    id BIGSERIAL PRIMARY KEY,
    run_datetime TEXT NOT NULL,
    date DATE NOT NULL,
    lines JSONB DEFAULT '[]'::jsonb,
    total_lines INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    warning_count INTEGER DEFAULT 0,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_run_datetime UNIQUE (run_datetime)
);
CREATE INDEX IF NOT EXISTS idx_daily_logs_date ON daily_logs(date);

-- ==============================================================================
-- Better Auth Schema for Next.js Authentication (User & Session Management)
-- ==============================================================================

CREATE TABLE IF NOT EXISTS "user" (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    "emailVerified" BOOLEAN NOT NULL DEFAULT FALSE,
    image TEXT,
    "createdAt" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    "updatedAt" TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS session (
    id TEXT PRIMARY KEY,
    "expiresAt" TIMESTAMPTZ NOT NULL,
    token TEXT NOT NULL UNIQUE,
    "createdAt" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    "updatedAt" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    "ipAddress" TEXT,
    "userAgent" TEXT,
    "userId" TEXT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account (
    id TEXT PRIMARY KEY,
    "accountId" TEXT NOT NULL,
    "providerId" TEXT NOT NULL,
    "userId" TEXT NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    "accessToken" TEXT,
    "refreshToken" TEXT,
    "idToken" TEXT,
    "accessTokenExpiresAt" TIMESTAMPTZ,
    "refreshTokenExpiresAt" TIMESTAMPTZ,
    scope TEXT,
    password TEXT,
    "createdAt" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    "updatedAt" TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS verification (
    id TEXT PRIMARY KEY,
    identifier TEXT NOT NULL,
    value TEXT NOT NULL,
    "expiresAt" TIMESTAMPTZ NOT NULL,
    "createdAt" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    "updatedAt" TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- ==============================================================================
-- Autopilot v1 Tables (Migration 003)
-- ==============================================================================

CREATE TABLE IF NOT EXISTS profile (
    instance_id TEXT PRIMARY KEY DEFAULT 'main',
    horizon TEXT NOT NULL DEFAULT 'swing',
    risk_pct NUMERIC(6, 4) NOT NULL DEFAULT 0.01,
    max_positions INTEGER NOT NULL DEFAULT 5,
    capital_inr NUMERIC(14, 4) NOT NULL DEFAULT 1000000.0,
    autopilot_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    slack_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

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
    status TEXT NOT NULL DEFAULT 'SKIPPED',
    skip_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_watchlist_instance_date_symbol UNIQUE (instance_id, date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_watchlist_date ON watchlist_entries(instance_id, date);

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

CREATE TABLE IF NOT EXISTS gate_results (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    date DATE NOT NULL,
    symbol TEXT NOT NULL,
    rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcome TEXT NOT NULL DEFAULT 'SKIPPED',
    failing_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_gate_instance_date_symbol UNIQUE (instance_id, date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_gate_date_symbol ON gate_results(instance_id, date, symbol);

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
    status TEXT NOT NULL DEFAULT 'QUEUED',
    expiry_reason TEXT,
    filled_date DATE,
    filled_price NUMERIC(12, 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_pending_instance_date_symbol UNIQUE (instance_id, created_date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_pending_orders_status ON pending_orders(instance_id, status);

CREATE TABLE IF NOT EXISTS alerts (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    kind TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'INFO',
    dedupe_key TEXT UNIQUE NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    delivered BOOLEAN NOT NULL DEFAULT FALSE,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(instance_id, created_at DESC);

CREATE TABLE IF NOT EXISTS lessons (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    week_start DATE NOT NULL,
    text TEXT NOT NULL,
    supporting_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_lessons_week ON lessons(instance_id, week_start DESC);

CREATE TABLE IF NOT EXISTS rule_proposals (
    id BIGSERIAL PRIMARY KEY,
    instance_id TEXT NOT NULL DEFAULT 'main',
    key TEXT NOT NULL,
    current_value TEXT NOT NULL,
    proposed_value TEXT NOT NULL,
    rationale TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_rule_proposals_status ON rule_proposals(instance_id, status);

CREATE TABLE IF NOT EXISTS rule_overrides (
    instance_id TEXT NOT NULL DEFAULT 'main',
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (instance_id, key)
);


-- ==============================================================================
-- Wallet Transactions (Migration 004)
-- ==============================================================================

CREATE TABLE IF NOT EXISTS wallet_transactions (
    id BIGSERIAL PRIMARY KEY,
    tx_id TEXT UNIQUE NOT NULL,
    instance_id TEXT NOT NULL DEFAULT 'main',
    side TEXT NOT NULL,
    amount_inr NUMERIC(14, 4) NOT NULL,
    balance_after_inr NUMERIC(14, 4) NOT NULL,
    reference TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_wallet_tx_instance_created
    ON wallet_transactions(instance_id, created_at DESC);


-- ==============================================================================
-- Bhavcopy Market Bars (Migration 005)
-- ==============================================================================

CREATE TABLE IF NOT EXISTS bhavcopy_bars (
    trade_date DATE NOT NULL,
    symbol TEXT NOT NULL,
    series TEXT NOT NULL,
    isin TEXT NOT NULL DEFAULT '',
    prev_close NUMERIC(14, 4),
    open NUMERIC(14, 4) NOT NULL,
    high NUMERIC(14, 4) NOT NULL,
    low NUMERIC(14, 4) NOT NULL,
    close NUMERIC(14, 4) NOT NULL,
    last_price NUMERIC(14, 4),
    avg_price NUMERIC(14, 4),
    volume BIGINT NOT NULL DEFAULT 0,
    turnover_lacs NUMERIC(16, 4),
    deliv_qty BIGINT,
    deliv_pct NUMERIC(8, 4),
    file_sha256 TEXT NOT NULL DEFAULT '',
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (trade_date, symbol, series)
);
CREATE INDEX IF NOT EXISTS idx_bhavcopy_bars_symbol_date
    ON bhavcopy_bars(symbol, trade_date DESC);
CREATE INDEX IF NOT EXISTS idx_bhavcopy_bars_date
    ON bhavcopy_bars(trade_date DESC);

CREATE TABLE IF NOT EXISTS bhavcopy_ingest_log (
    trade_date DATE PRIMARY KEY,
    file_sha256 TEXT NOT NULL DEFAULT '',
    row_count INT NOT NULL DEFAULT 0,
    universe_count INT NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'nse_bhavcopy',
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
