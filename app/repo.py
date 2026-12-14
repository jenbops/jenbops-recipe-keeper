from .db import get_conn
from .ingredients import parse_ingredients

# SQL snippet: collects a recipe's tag names into a list ('{}' = empty list)
TAGS_AGG = (
    "coalesce(array_agg(t.name ORDER BY t.name) "
    "FILTER (WHERE t.name IS NOT NULL), '{}')"
)


def set_tags(conn, recipe_id: int, tags: list[str]):
    # clean tags: trim spaces, lowercase, remove duplicates and blanks
    for name in {t.strip().lower() for t in tags if t.strip()}:
        tag_id = conn.execute(
            "INSERT INTO tags (name) VALUES (%s) "
            "ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (name,),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO recipe_tags (recipe_id, tag_id) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING",
            (recipe_id, tag_id),
        )
def set_ingredients(conn, recipe_id: int, text: str, step_nos: list | None = None):
    # replace this recipe's rows with fresh ones read from the typed text.
    # step_nos: the step each ingredient joins, by row order (from the edit form).
    # None = this save carries no step choices, so keep the ones already stored.
    if step_nos is None:
        keep = {
            r["position"]: r["step_no"]
            for r in conn.execute(
                "SELECT position, step_no FROM ingredients WHERE recipe_id = %s", (recipe_id,)
            ).fetchall()
        }
    else:
        keep = {i + 1: n for i, n in enumerate(step_nos)}
    conn.execute("DELETE FROM ingredients WHERE recipe_id = %s", (recipe_id,))
    for row in parse_ingredients(text or ""):
        conn.execute(
            "INSERT INTO ingredients (recipe_id, position, quantity, unit, name, note, "
            "original_text, section, step_no) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (recipe_id, row["position"], row["quantity"], row["unit"],
             row["name"], row["note"], row["original_text"], row["section"],
             keep.get(row["position"])),
        )


def set_steps(conn, recipe_id: int, steps: list[dict] | None):
    # replace this recipe's separate steps. None = leave them alone (e.g. a JSON API save).
    if steps is None:
        return
    conn.execute("DELETE FROM recipe_steps WHERE recipe_id = %s", (recipe_id,))
    for s in steps:
        conn.execute(
            "INSERT INTO recipe_steps (recipe_id, position, text, is_prep) VALUES (%s, %s, %s, %s)",
            (recipe_id, s["position"], s["text"], s["is_prep"]),
        )


PHOTO = "(SELECT p.token FROM recipe_photos p WHERE p.recipe_id = r.id) AS photo"


def set_photo(conn, recipe_id: int, token: str | None, remove: bool = False):
    # attach the photo held for this form, or remove the current one. Neither: leave it.
    if remove:
        conn.execute("DELETE FROM recipe_photos WHERE recipe_id = %s", (recipe_id,))
    elif token and conn.execute(
        "SELECT 1 FROM recipe_photos WHERE token = %s AND recipe_id IS NULL", (token,)
    ).fetchone():
        conn.execute("DELETE FROM recipe_photos WHERE recipe_id = %s", (recipe_id,))
        conn.execute("UPDATE recipe_photos SET recipe_id = %s WHERE token = %s", (recipe_id, token))


def create_recipe(d: dict) -> int:
    with get_conn() as conn:  # commits when the block ends successfully
        rid = conn.execute(
            # NEW: three more columns and three more %s placeholders
            "INSERT INTO recipes (title, ingredients, steps, source_url, notes, "
            "servings, prep_minutes, cook_minutes) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                d["title"], d["ingredients"], d["steps"], d["source_url"], d["notes"],
                d.get("servings"), d.get("prep_minutes"), d.get("cook_minutes"),  # NEW
            ),
        ).fetchone()["id"]
        set_tags(conn, rid, d["tags"])
        set_ingredients(conn, rid, d["ingredients"], d.get("ingredient_steps"))
        set_steps(conn, rid, d.get("grid_steps"))
        set_photo(conn, rid, d.get("photo_token"), d.get("remove_photo"))
    return rid


def update_recipe(rid: int, d: dict) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE recipes SET title=%s, ingredients=%s, steps=%s, source_url=%s, "
            "notes=%s, servings=%s, prep_minutes=%s, cook_minutes=%s, "  # NEW
            "updated_at=now() WHERE id=%s RETURNING id",
            (
                d["title"], d["ingredients"], d["steps"], d["source_url"], d["notes"],
                d.get("servings"), d.get("prep_minutes"), d.get("cook_minutes"),  # NEW
                rid,
            ),
        ).fetchone()
        if row is None:
            return False
        # replace the tag set: remove old links, then add the new ones
        conn.execute("DELETE FROM recipe_tags WHERE recipe_id = %s", (rid,))
        set_tags(conn, rid, d["tags"])
        set_ingredients(conn, rid, d["ingredients"], d.get("ingredient_steps"))
        set_steps(conn, rid, d.get("grid_steps"))
        set_photo(conn, rid, d.get("photo_token"), d.get("remove_photo"))
    return True


def delete_recipe(rid: int) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "DELETE FROM recipes WHERE id = %s RETURNING id", (rid,)
        ).fetchone()
    return row is not None


# the two lists a recipe can be on: (which recipes, in what order)
VIEWS = {
    "next": ("r.queued_at IS NOT NULL", "r.queued_at, r.id"),  # in the order they were chosen
    "made": ("r.made_at IS NOT NULL", "r.made_at DESC, r.id DESC"),  # most recent first
}


def list_recipes(q: str | None = None, tags: list[str] | None = None, saved: bool = False, view: str = ""):
    where, params = [], []
    order = "r.created_at DESC"
    if view in VIEWS:
        condition, order = VIEWS[view]
        where.append(condition)
    if saved:
        where.append("r.is_favorite")
    if q:
        where.append("r.search_vector @@ websearch_to_tsquery('english', %s)")
        params.append(q)
    if tags:
        tags = [t.strip().lower() for t in tags]
        # recipe must have ALL requested tags
        where.append(
            "r.id IN (SELECT rt2.recipe_id FROM recipe_tags rt2 "
            "JOIN tags t2 ON t2.id = rt2.tag_id WHERE t2.name = ANY(%s) "
            "GROUP BY rt2.recipe_id HAVING count(*) = %s)"
        )
        params += [tags, len(tags)]
    sql = (
        f"SELECT r.id, r.title, r.servings, r.prep_minutes, r.cook_minutes, r.is_favorite, r.queued_at, r.made_at, {PHOTO}, {TAGS_AGG} AS tags "
        "FROM recipes r "
        "LEFT JOIN recipe_tags rt ON rt.recipe_id = r.id "
        "LEFT JOIN tags t ON t.id = rt.tag_id "
        + ("WHERE " + " AND ".join(where) + " " if where else "")
        + f"GROUP BY r.id ORDER BY {order}"
    )
    with get_conn() as conn:
        return conn.execute(sql, params).fetchall()


def get_recipe(rid: int):
    with get_conn() as conn:
        recipe = conn.execute(
            "SELECT r.id, r.title, r.ingredients, r.steps, r.source_url, r.notes, "
            "r.servings, r.prep_minutes, r.cook_minutes, r.queued_at, r.made_at, "
            f"{PHOTO}, {TAGS_AGG} AS tags "
            "FROM recipes r "
            "LEFT JOIN recipe_tags rt ON rt.recipe_id = r.id "
            "LEFT JOIN tags t ON t.id = rt.tag_id "
            "WHERE r.id = %s GROUP BY r.id",
            (rid,),
        ).fetchone()
        if recipe is None:
            return None
        recipe["ingredient_rows"] = conn.execute(
            "SELECT position, quantity, unit, name, note, original_text, section, step_no "
            "FROM ingredients WHERE recipe_id = %s ORDER BY position",
            (rid,),
        ).fetchall()
        recipe["step_rows"] = conn.execute(
            "SELECT position, text, is_prep FROM recipe_steps "
            "WHERE recipe_id = %s ORDER BY position",
            (rid,),
        ).fetchall()
    return recipe


def set_favorite(rid: int, saved: bool):
    """Save or unsave. Returns the recipe's id and title, or None if there is no such recipe.

    updated_at is left alone, so saving a recipe does not change which one is featured.
    """
    with get_conn() as conn:
        return conn.execute(
            "UPDATE recipes SET is_favorite = %s WHERE id = %s RETURNING id, title, is_favorite",
            (saved, rid),
        ).fetchone()


def set_mark(rid: int, mark: str, on: bool):
    """Put a recipe on or off "Make next" or "Made". None if there is no such recipe.

    Making a recipe takes it off "Make next". updated_at is left alone, as for saving.
    """
    if mark == "next":
        change = "queued_at = " + ("coalesce(queued_at, now())" if on else "NULL")
    else:
        change = "made_at = now(), queued_at = NULL" if on else "made_at = NULL"
    with get_conn() as conn:
        return conn.execute(
            f"UPDATE recipes SET {change} WHERE id = %s RETURNING id, queued_at, made_at", (rid,)
        ).fetchone()


def featured_recipe():
    """The most recently updated recipe (ties go to the newest id), so the pick is stable."""
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, title, servings, prep_minutes, cook_minutes, notes FROM recipes "
            "ORDER BY updated_at DESC, id DESC LIMIT 1"
        ).fetchone()


def count_recipes() -> int:
    with get_conn() as conn:
        return conn.execute("SELECT count(*) AS n FROM recipes").fetchone()["n"]


def list_tags():
    with get_conn() as conn:
        return conn.execute(
            "SELECT t.name, count(rt.recipe_id) AS recipes "
            "FROM tags t LEFT JOIN recipe_tags rt ON rt.tag_id = t.id "
            "GROUP BY t.id ORDER BY t.name"
        ).fetchall()