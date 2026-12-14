-- Recipe photos, kept in the database so backups include them. Safe to run twice.
-- A photo with no recipe_id is waiting on an unsaved form; old ones are cleared out.
CREATE TABLE IF NOT EXISTS recipe_photos (
    token        TEXT PRIMARY KEY,
    recipe_id    BIGINT UNIQUE REFERENCES recipes(id) ON DELETE CASCADE,
    content_type TEXT NOT NULL,
    data         BYTEA NOT NULL,
    ai_generated BOOLEAN NOT NULL DEFAULT false,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
