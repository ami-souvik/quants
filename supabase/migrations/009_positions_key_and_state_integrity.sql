-- Migration 009: Positions surrogate PK & open-position uniqueness (W2)
--
-- IMPORTANT: Take a full backup BEFORE applying this migration to any live database:
--   pg_dump --no-owner --no-acl "$DATABASE_URL" | gzip > pre-009-backup.sql.gz
-- Also run the read-only state audit first:
--   python -m trader.scripts.audit_state
-- Ensure there are no duplicate OPEN rows per (instance_id, ticker) before applying.
--
-- Safe to run multiple times (idempotent).
--
-- ── ROLLBACK (run manually only if reverting 009) ────────────────────────────
-- DROP INDEX IF EXISTS idx_positions_open_unique;
-- ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_pkey;
-- -- WARNING: Restoring ticker as PK fails if multiple rows exist for the same ticker.
-- -- Deduplicate to latest row per ticker first if needed.
-- ALTER TABLE positions ADD PRIMARY KEY (ticker);
-- ALTER TABLE positions DROP COLUMN IF EXISTS id;
-- ─────────────────────────────────────────────────────────────────────────────

-- 1. Add surrogate primary key column `id`
ALTER TABLE positions
    ADD COLUMN IF NOT EXISTS id BIGSERIAL;

-- 2. Move primary key from (ticker) to (id) if ticker is still the PK
DO $$
DECLARE
    pk_cols TEXT[];
BEGIN
    SELECT array_agg(a.attname ORDER BY u.ord)
      INTO pk_cols
      FROM pg_constraint c
      JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
      JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = u.attnum
     WHERE c.conrelid = 'positions'::regclass
       AND c.contype = 'p';

    IF pk_cols IS NULL THEN
        ALTER TABLE positions ADD PRIMARY KEY (id);
    ELSIF pk_cols <> ARRAY['id']::TEXT[] THEN
        ALTER TABLE positions DROP CONSTRAINT positions_pkey;
        ALTER TABLE positions ADD PRIMARY KEY (id);
    END IF;
END $$;

-- 3. Normalize any stale closed rows that still carry status = 'OPEN'
UPDATE positions
   SET status = COALESCE(exit_reason, 'TIME_EXIT')
 WHERE is_closed = TRUE
   AND status = 'OPEN';

-- 4. Enforce at most one OPEN position per (instance_id, ticker) while preserving closed history
CREATE UNIQUE INDEX IF NOT EXISTS idx_positions_open_unique
    ON positions(instance_id, ticker)
    WHERE status = 'OPEN';
