-- Migration 011: Include instance_id in primary/unique keys of legacy tables (W13)
--
-- IMPORTANT: Take a full backup BEFORE applying:
--   pg_dump --no-owner --no-acl "$DATABASE_URL" | gzip > pre-011-backup.sql.gz
--
-- Safe to run multiple times (idempotent).
--
-- ── ROLLBACK (fails if multiple instances share the same date/key) ───────────
-- ALTER TABLE nav_history DROP CONSTRAINT IF EXISTS nav_history_pkey;
-- ALTER TABLE nav_history ADD PRIMARY KEY (date);
-- ALTER TABLE portfolio_metrics DROP CONSTRAINT IF EXISTS portfolio_metrics_pkey;
-- ALTER TABLE portfolio_metrics ADD PRIMARY KEY (run_date);
-- ALTER TABLE daily_reports DROP CONSTRAINT IF EXISTS daily_reports_pkey;
-- ALTER TABLE daily_reports ADD PRIMARY KEY (run_date);
-- ALTER TABLE daily_logs DROP CONSTRAINT IF EXISTS unique_run_datetime;
-- ALTER TABLE daily_logs ADD CONSTRAINT unique_run_datetime UNIQUE (run_datetime);
-- ALTER TABLE decisions DROP CONSTRAINT IF EXISTS unique_date_ticker_agent;
-- ALTER TABLE decisions ADD CONSTRAINT unique_date_ticker_agent UNIQUE (date, ticker, agent);
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
DECLARE
    pk_cols TEXT[];
BEGIN
    -- nav_history PK -> (instance_id, date)
    SELECT array_agg(a.attname ORDER BY u.ord) INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'nav_history'::regclass AND c.contype = 'p';
    IF pk_cols IS DISTINCT FROM ARRAY['instance_id', 'date']::TEXT[] THEN
        ALTER TABLE nav_history DROP CONSTRAINT IF EXISTS nav_history_pkey;
        ALTER TABLE nav_history ADD PRIMARY KEY (instance_id, date);
    END IF;

    -- portfolio_metrics PK -> (instance_id, run_date)
    SELECT array_agg(a.attname ORDER BY u.ord) INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'portfolio_metrics'::regclass AND c.contype = 'p';
    IF pk_cols IS DISTINCT FROM ARRAY['instance_id', 'run_date']::TEXT[] THEN
        ALTER TABLE portfolio_metrics DROP CONSTRAINT IF EXISTS portfolio_metrics_pkey;
        ALTER TABLE portfolio_metrics ADD PRIMARY KEY (instance_id, run_date);
    END IF;

    -- daily_reports PK -> (instance_id, run_date)
    SELECT array_agg(a.attname ORDER BY u.ord) INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'daily_reports'::regclass AND c.contype = 'p';
    IF pk_cols IS DISTINCT FROM ARRAY['instance_id', 'run_date']::TEXT[] THEN
        ALTER TABLE daily_reports DROP CONSTRAINT IF EXISTS daily_reports_pkey;
        ALTER TABLE daily_reports ADD PRIMARY KEY (instance_id, run_date);
    END IF;

    -- daily_logs UNIQUE -> (instance_id, run_datetime)
    SELECT array_agg(a.attname ORDER BY u.ord) INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'daily_logs'::regclass AND c.conname = 'unique_run_datetime';
    IF pk_cols IS DISTINCT FROM ARRAY['instance_id', 'run_datetime']::TEXT[] THEN
        ALTER TABLE daily_logs DROP CONSTRAINT IF EXISTS unique_run_datetime;
        ALTER TABLE daily_logs ADD CONSTRAINT unique_run_datetime UNIQUE (instance_id, run_datetime);
    END IF;

    -- decisions UNIQUE -> (instance_id, date, ticker, agent)
    SELECT array_agg(a.attname ORDER BY u.ord) INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'decisions'::regclass AND c.conname = 'unique_date_ticker_agent';
    IF pk_cols IS DISTINCT FROM ARRAY['instance_id', 'date', 'ticker', 'agent']::TEXT[] THEN
        ALTER TABLE decisions DROP CONSTRAINT IF EXISTS unique_date_ticker_agent;
        ALTER TABLE decisions ADD CONSTRAINT unique_date_ticker_agent UNIQUE (instance_id, date, ticker, agent);
    END IF;
END $$;
