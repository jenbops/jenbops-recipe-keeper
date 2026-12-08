import os
from pathlib import Path

import psycopg
from conftest import make_recipe

from app import repo

MIGRATION = Path(__file__).resolve().parent.parent / "db" / "migrations" / "006_recipe_favorites.sql"
HTMX = {"HX-Request": "true"}


def save(client, rid, saved="true", headers=HTMX):
    return client.post(f"/r/{rid}/favorite", data={"saved": saved}, headers=headers, follow_redirects=False)


def test_saving_persists_and_can_be_undone(client):
    rid = make_recipe(client, title="Brownies")
    assert 'aria-label="Save Brownies"' in client.get("/").text
    reply = save(client, rid)
    assert reply.status_code == 200 and 'aria-label="Remove Brownies from saved"' in reply.text
    assert 'class="on"' in client.get("/").text
    assert 'aria-label="Save Brownies"' in save(client, rid, "false").text


def test_saving_twice_stays_saved(client):
    rid = make_recipe(client)
    save(client, rid)
    save(client, rid)
    assert [r["id"] for r in repo.list_recipes(saved=True)] == [rid]


def test_bookmark_is_not_inside_the_card_link(client):
    make_recipe(client)
    card = client.get("/partials/list").text
    assert card.index("</a>") < card.index('class="bookmark"')


def test_saved_view_combines_with_search(client):
    kept = make_recipe(client, title="Chili Kept")
    make_recipe(client, title="Chili Other")
    save(client, kept)
    page = client.get("/?saved=1").text
    assert "Chili Kept" in page and "Chili Other" not in page and "Saved recipes" in page
    response = client.get("/partials/list", params={"saved": 1, "q": "chili"})
    assert "Chili Kept" in response.text and "Chili Other" not in response.text
    assert response.headers["HX-Replace-Url"] == "/?saved=1&q=chili"


def test_saved_view_when_empty(client):
    make_recipe(client)
    assert "No saved recipes yet" in client.get("/?saved=1").text


def test_saving_does_not_change_the_featured_recipe(client):
    first = make_recipe(client, title="First")
    make_recipe(client, title="Second")
    save(client, first)
    assert 'id="featured-title">Second<' in client.get("/").text


def test_editing_keeps_a_recipe_saved(client):
    rid = make_recipe(client)
    save(client, rid)
    client.post(f"/r/{rid}/edit", data={"title": "Renamed"})
    assert [r["title"] for r in repo.list_recipes(saved=True)] == ["Renamed"]


def test_cross_site_save_is_blocked(client):
    rid = make_recipe(client)
    reply = save(client, rid, headers={"Origin": "https://evil.example"})
    assert reply.status_code == 403
    assert repo.list_recipes(saved=True) == []


def test_without_javascript_the_button_redirects(client):
    rid = make_recipe(client)
    assert save(client, rid, headers={}).status_code == 303


def test_unknown_recipe_is_not_found(client):
    assert save(client, 9999).status_code == 404


def test_migration_006_is_safe_to_run_twice(test_database):
    sql = MIGRATION.read_text()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(sql)
        conn.execute(sql)
