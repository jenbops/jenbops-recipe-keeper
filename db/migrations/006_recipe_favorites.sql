-- Saved (favorite) recipes. Safe to run twice; no existing data is changed.
ALTER TABLE recipes ADD COLUMN IF NOT EXISTS is_favorite BOOLEAN NOT NULL DEFAULT false;
