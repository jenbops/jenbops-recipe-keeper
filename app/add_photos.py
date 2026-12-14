"""Give photos to recipes saved without one.

    python -m app.add_photos --dry-run [--id N ...]   list the recipes, fetch and write nothing
    python -m app.add_photos --apply [--id N ...]     add the photos

Uses the source page's photo when the recipe has a link, otherwise an AI one.
A recipe that already has a photo is never touched, so it is safe to run again.
"""
import argparse
from urllib.parse import urljoin

from . import photo_ai, photos, repo
from .db import get_conn
from .page_fetch import FetchError, fetch_image, fetch_page
from .recipe_parse import parse_recipe

MAX_FAILURES = 3  # in a row: the AI token is wrong or today's allowance is used up


def without_photo(conn, ids: list[int] | None = None) -> list[dict]:
    return conn.execute(
        "SELECT id, title, ingredients, steps, source_url FROM recipes r "
        "WHERE NOT EXISTS (SELECT 1 FROM recipe_photos p WHERE p.recipe_id = r.id) "
        "AND (%(ids)s::bigint[] IS NULL OR r.id = ANY(%(ids)s)) ORDER BY id",
        {"ids": ids},
    ).fetchall()


def has_link(recipe: dict) -> bool:
    return (recipe["source_url"] or "").startswith(("http://", "https://"))


def page_photo(recipe: dict) -> dict | None:
    """The photo on the recipe's source page, if it can still be had."""
    if not has_link(recipe):
        return None
    try:
        url, page = fetch_page(recipe["source_url"])
        # only a page with recipe data: other pages' preview images are often logos
        address = (parse_recipe(page) or {}).get("image_url")
        return photos.store(fetch_image(urljoin(url, address))) if address else None
    except (FetchError, ValueError):
        return None


def ai_photo(recipe: dict) -> dict:
    data = photo_ai.generate(recipe["title"], recipe["ingredients"], recipe["steps"])
    photo = photos.store(data, ai_generated=True)
    if not photo:
        raise photo_ai.PhotoError("The AI service didn't send a picture.")
    return photo


def add_photos(recipes: list[dict]) -> int:
    """Returns how many recipes are still without a photo."""
    added = failures = 0
    for recipe in recipes:
        label = f"{recipe['id']}: {recipe['title']}"
        try:
            photo = page_photo(recipe) or ai_photo(recipe)
        except photo_ai.PhotoError as problem:
            print(f"FAILED  {label} ({problem})", flush=True)
            failures += 1
            if failures == MAX_FAILURES:
                print(f"Stopping after {failures} failures in a row. Run it again later.")
                break
            continue
        failures = 0
        with get_conn() as conn:
            repo.set_photo(conn, recipe["id"], photo["token"])
        added += 1
        print(f"{'AI    ' if photo['ai_generated'] else 'page  '}  {label}", flush=True)
    print(f"Added {added} photo(s); {len(recipes) - added} recipe(s) still without one.")
    return len(recipes) - added


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Add photos to recipes that have none.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--id", type=int, nargs="+", help="only these recipes")
    args = parser.parse_args(argv)

    with get_conn() as conn:
        recipes = without_photo(conn, args.id)
    if args.dry_run:
        for recipe in recipes:
            print(f"{recipe['id']}: {recipe['title']} -> {'page photo, else AI' if has_link(recipe) else 'AI'}")
        print(f"{len(recipes)} recipe(s) without a photo. Nothing was written.")
        return
    if not photo_ai.configured():
        parser.error("set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_AI_TOKEN in .env first")
    add_photos(recipes)


if __name__ == "__main__":
    main()
