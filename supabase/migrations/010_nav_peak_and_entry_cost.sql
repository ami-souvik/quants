-- Migration 010: Persist peak_nav_inr on nav_history (W6) and entry_cost_inr on positions (W8)
--
-- Additive and reversible. Safe to run multiple times (idempotent).
--
-- ── ROLLBACK ─────────────────────────────────────────────────────────────────
-- ALTER TABLE nav_history DROP COLUMN IF EXISTS peak_nav_inr;
-- ALTER TABLE positions DROP COLUMN IF EXISTS entry_cost_inr;
-- ─────────────────────────────────────────────────────────────────────────────

ALTER TABLE nav_history
    ADD COLUMN IF NOT EXISTS peak_nav_inr NUMERIC(14, 4);

ALTER TABLE positions
    ADD COLUMN IF NOT EXISTS entry_cost_inr NUMERIC(12, 4) NOT NULL DEFAULT 0;

-- Backfill peak_nav_inr for existing rows as running max per instance_id
WITH peaks AS (
    SELECT instance_id, date,
           MAX(nav_inr) OVER (PARTITION BY instance_id ORDER BY date ASC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_peak
      FROM nav_history
)
UPDATE nav_history n
   SET peak_nav_inr = p.running_peak
  FROM peaks p
 WHERE n.instance_id = p.instance_id
   AND n.date = p.date
   AND n.peak_nav_inr IS NULL;
