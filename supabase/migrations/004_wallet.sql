-- Additive migration 004: Persistent wallet_transactions audit ledger (per instance_id)
-- Supports both PaperWallet and future BrokerWallet integrations with identical schema.

CREATE TABLE IF NOT EXISTS wallet_transactions (
    id BIGSERIAL PRIMARY KEY,
    tx_id TEXT UNIQUE NOT NULL,
    instance_id TEXT NOT NULL DEFAULT 'main',
    side TEXT NOT NULL, -- 'DEBIT' | 'CREDIT'
    amount_inr NUMERIC(14, 4) NOT NULL,
    balance_after_inr NUMERIC(14, 4) NOT NULL,
    reference TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_wallet_tx_instance_created
    ON wallet_transactions(instance_id, created_at DESC);
