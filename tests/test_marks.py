"""The "Make next" list and the "Made" history."""
import os
from pathlib import Path

import psycopg
from conftest import make_recipe

from app import repo

MIGRATION = Path(__file__).resolve().parent.parent / "db" / "migrations" / "008_recipe_queue_and_made.sql"
HTMX = {"HX-Request": "true"}


def mark(client, rid, which="next", on="true", headers=HTMX):
    return client.post(f"/r/{rid}/mark", data={"mark": which, "on": on}, headers=headers, follow_redirects=False)


def ids(view):
    return [r["id"] for r in repo.list_recipes(view=view)]


def test_make_next_keeps_the_order_chosen(client):
    first, second = make_recipe(client), make_recipe(client)
    mark(client, second)
    mark(client, first)
    mark(client, second)  # pressing again doesn't move it to the back
    assert ids("next") == [second, first]
    mark(client, second, on="false")
    assert ids("next") == [first]


def test_making_it_moves_it_from_next_to_made(client):
    rid = make_recipe(client)
    mark(client, rid)
    reply = mark(client, rid, "made")
    assert "✓ Made" in reply.text and ">Make next<" in reply.text
    assert ids("next") == [] and ids("made") == [rid]


def test_newest_made_is_first_and_can_be_undone(client):
    old, new = make_recipe(client), make_recipe(client)
    mark(client, old, "made")
    mark(client, new, "made")
    assert ids("made") == [new, old]
    mark(client, new, "made", "false")
    assert ids("made") == [old]


def test_a_made_recipe_can_be_queued_again(client):
    rid = make_recipe(client)
    mark(client, rid, "made")
    mark(client, rid)
    assert ids("next") == [rid] and ids("made") == [rid]


def test_the_views_search_and_show_only_their_own(client):
    kept = make_recipe(client, title="Chili Kept")
    make_recipe(client, title="Chili Other")
    mark(client, kept)
    page = client.get("/?view=next").text
    assert "Chili Kept" in page and "Chili Other" not in page
    response = client.get("/partials/list", params={"view": "next", "q": "chili"})
    assert "Chili Kept" in response.text and "Chili Other" not in response.text
    assert response.headers["HX-Replace-Url"] == "/?view=next&q=chili"


def test_empty_views_explain_themselves(client):
    make_recipe(client)
    assert "Nothing to make next yet" in client.get("/?view=next").text
    assert "No made recipes yet" in client.get("/?view=made").text


def test_buttons_show_on_cards_and_the_recipe_page(client):
    rid = make_recipe(client)
    for page in (client.get("/").text, client.get(f"/r/{rid}").text):
        assert ">Make next<" in page and ">I made this<" in page


def test_marking_does_not_change_the_featured_recipe(client):
    first = make_recipe(client, title="First")
    make_recipe(client, title="Second")
    mark(client, first, "made")
    assert 'id="featured-title">Second<' in client.get("/").text


def test_editing_keeps_the_marks(client):
    rid = make_recipe(client)
    mark(client, rid)
    client.post(f"/r/{rid}/edit", data={"title": "Renamed"})
    assert ids("next") == [rid]


def test_refuses_bad_requests(client):
    rid = make_recipe(client)
    assert mark(client, rid, headers={"Origin": "https://evil.example"}).status_code == 403
    assert mark(client, rid, "other").status_code == 422
    assert mark(client, 9999).status_code == 404
    assert mark(client, rid, headers={}).status_code == 303
    assert ids("next") == [rid]


def test_migration_008_is_safe_to_run_twice(test_database):
    sql = MIGRATION.read_text()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(sql)
        conn.execute(sql)
