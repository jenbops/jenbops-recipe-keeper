"""Convert pasted recipes that have no grid steps yet.

    python -m app.convert --dry-run [--id N ...]    show what would change, write nothing
    python -m app.convert --apply --id N ...        add the grid to the named recipes
        --replace-text   also replace the stored ingredients and steps with the cleaned text

Recipes that already have steps are never touched, so running it twice is safe.
"""
import argparse

from . import repo
from .cleanup import _EMOJI, clean_ingredients, clean_steps, clean_steps_text, match_ingredients
from .db import get_conn
from .ingredients import parse_ingredients


def propose(recipe: dict) -> dict:
    ingredients, tags, dropped = clean_ingredients(recipe["ingredients"])
    result = clean_steps(recipe["steps"])
    rows = parse_ingredients(ingredients)
    return {
        "ingredients_text": ingredients,
        "steps_text": clean_steps_text(recipe["steps"]),
        "rows": rows,
        "matches": match_ingredients(rows, result["steps"]),
        "steps": result["steps"],
        "tags": list(dict.fromkeys(tags + result["tags"])),
        "dropped": dropped + result["dropped"],
        "incomplete": result["incomplete"],
    }


def unconverted(conn, ids: list[int] | None = None) -> list[dict]:
    return conn.execute(
        "SELECT id, title, ingredients, steps FROM recipes r "
        "WHERE NOT EXISTS (SELECT 1 FROM recipe_steps s WHERE s.recipe_id = r.id) "
        "AND (%(ids)s::bigint[] IS NULL OR r.id = ANY(%(ids)s)) ORDER BY id",
        {"ids": ids},
    ).fetchall()


def report(recipe: dict, p: dict) -> str:
    out = [f"=== {recipe['id']}: {recipe['title']}"]
    if p["incomplete"]:
        out.append("!! INCOMPLETE: the steps stop mid-recipe")
    if _EMOJI.search(recipe["title"]):
        out.append("!! title has an emoji (left as is)")
    out.append("STEPS")
    for s in p["steps"]:
        out.append(f" {s['position']}. {'[prep] ' if s['is_prep'] else ''}{s['text']}")
    out.append("INGREDIENTS -> step (why)")
    section = None
    first = next((s["position"] for s in p["steps"] if not s["is_prep"]), None)
    for row, m in zip(p["rows"], p["matches"]):
        if row["section"] != section:
            section = row["section"]
            out.append(f" [{section}]")
        where = f"{m['step_no']} ({m['reason']})" if m["step_no"] else f"{first} (NO MATCH)"
        out.append(f" - {row['original_text']} -> {where}")
    out.append("DROPPED: " + (" | ".join(p["dropped"]) or "nothing"))
    out.append("TAG CANDIDATES: " + (", ".join(p["tags"]) or "none"))
    return "\n".join(out)


def apply_recipe(recipe_id: int, replace_text: bool = False) -> bool:
    """Convert one recipe in one transaction. False if there was nothing to do."""
    with get_conn() as conn:  # commits only if the whole block succeeds
        # lock the recipe so a save from the web page cannot slip in between
        conn.execute("SELECT 1 FROM recipes WHERE id = %s FOR UPDATE", (recipe_id,))
        found = unconverted(conn, [recipe_id])
        if not found:
            return False
        recipe = found[0]
        p = propose(recipe)
        if not p["steps"] or not p["rows"]:
            return False
        # rows are built from the cleaned text even when the stored text is left alone
        repo.set_ingredients(conn, recipe_id, p["ingredients_text"], [m["step_no"] for m in p["matches"]])
        repo.set_steps(conn, recipe_id, p["steps"])
        repo.set_tags(conn, recipe_id, p["tags"])
        if replace_text:
            conn.execute(
                "UPDATE recipes SET ingredients = %s, steps = %s, updated_at = now() WHERE id = %s",
                (p["ingredients_text"], p["steps_text"], recipe_id),
            )
    return True


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--id", type=int, nargs="+", help="only these recipes (required with --apply)")
    parser.add_argument("--original", action="store_true", help="also print the stored text")
    parser.add_argument("--replace-text", action="store_true")
    args = parser.parse_args(argv)
    if args.apply:
        if not args.id:
            parser.error("--apply needs --id, so only recipes you reviewed are changed")
        for recipe_id in args.id:
            done = apply_recipe(recipe_id, args.replace_text)
            print(f"{recipe_id}: {'converted' if done else 'skipped'}")
        return
    with get_conn() as conn:
        conn.read_only = True  # the database itself refuses writes
        for recipe in unconverted(conn, args.id):
            if args.original:
                print(f"--- ORIGINAL {recipe['id']}\n{recipe['ingredients']}\n\n{recipe['steps']}\n")
            print(report(recipe, propose(recipe)) + "\n")


if __name__ == "__main__":
    main()
