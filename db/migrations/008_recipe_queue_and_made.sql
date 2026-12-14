-- "Make next" list and "Made" history. Safe to run twice; no existing data is changed.
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS queued_at TIMESTAMPTZ;
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS made_at TIMESTAMPTZ;
