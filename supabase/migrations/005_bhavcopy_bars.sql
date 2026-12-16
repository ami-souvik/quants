-- 005_bhavcopy_bars.sql
-- Shared exchange EOD bar store populated from NSE sec_bhavdata_full CSVs (with yfinance fallback).
-- Keyed by (trade_date, symbol, series) so EQ and BE stay intact and BL/block-deal rows cannot corrupt volume.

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
