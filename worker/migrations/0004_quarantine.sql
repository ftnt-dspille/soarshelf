-- Ledger of what is sitting in the private R2 quarantine bucket. One row per
-- object: inserted before the R2 write, deleted after the R2 delete. The sum
-- of `bytes` is the bucket's size as far as the Worker is concerned, which
-- makes the byte cap an atomic check (see guards.ts). Rows left behind by a
-- failed delete or a crashed intake are swept by the daily cron.
CREATE TABLE quarantine (
  id          TEXT PRIMARY KEY,           -- submission id (32 hex chars)
  bytes       INTEGER NOT NULL,
  created_at  TEXT NOT NULL               -- ISO, for the stale sweep
);
CREATE INDEX quarantine_by_age ON quarantine (created_at);
