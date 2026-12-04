-- Recipe grid view: separate, ordered steps per recipe, and the step each ingredient joins.
-- Safe to run twice.
CREATE TABLE IF NOT EXISTS recipe_steps (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipe_id BIGINT  NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    text      TEXT    NOT NULL,
    is_prep   BOOLEAN NOT NULL DEFAULT false,
    UNIQUE (recipe_id, position)
);

-- position of the step where the ingredient joins; NULL = not assigned
ALTER TABLE ingredients ADD COLUMN IF NOT EXISTS step_no INTEGER;
