import os

import psycopg
from conftest import make_recipe


def test_featured_recipe_is_the_most_recently_updated_and_stable(client):
    old = make_recipe(client, title="Old Stew")
    make_recipe(client, title="New Salad")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("UPDATE recipes SET updated_at = now() + interval '1 hour' WHERE id = %s", (old,))
    first = client.get("/").text
    assert 'id="featured-title">Old Stew<' in first
    assert first == client.get("/").text


def test_featured_description_needs_a_real_sentence(client):
    make_recipe(client, notes="Nutrition Facts (per serving)\n330")
    assert "Nutrition Facts" not in client.get("/").text
    make_recipe(client, notes="A cozy weeknight pot of chili. Freezes well.")
    page = client.get("/").text
    assert "A cozy weeknight pot of chili." in page and "Freezes well" not in page


def test_cards_show_total_time_and_at_most_three_tags(client):
    make_recipe(client, prep_minutes=10, cook_minutes=25, servings=4, tags=["a", "b", "c", "zzz"])
    html = client.get("/partials/list").text
    assert "35 min" in html and "Serves 4" in html
    assert html.count("<em>") == 3


def test_search_and_tag_chips_combine(client):
    make_recipe(client, title="Chili One", tags=["dinner"])
    make_recipe(client, title="Chili Two", tags=["lunch"])
    make_recipe(client, title="Toast", ingredients="bread", steps="toast", tags=["dinner"])
    response = client.get("/partials/list", params={"q": "chili", "tag": "dinner"})
    assert "Chili One" in response.text
    assert "Chili Two" not in response.text and "Toast" not in response.text
    assert response.headers["HX-Replace-Url"] == "/?q=chili&tag=dinner"
    # a full page load of that address keeps both filters
    page = client.get("/?q=chili&tag=dinner").text
    assert 'value="chili"' in page and 'value="dinner" form="search-form" checked' in page


def test_chips_list_the_most_used_tags_first(client):
    make_recipe(client, tags=["rare", "common"])
    make_recipe(client, tags=["common"])
    page = client.get("/").text
    assert page.index('value="common"') < page.index('value="rare"')


def test_empty_state_clear_search_resets_everything(client):
    make_recipe(client)
    html = client.get("/partials/list", params={"q": "nothing-here", "tag": "vegetarian"}).text
    assert "No recipes found" in html
    assert '<a class="btn" href="/">Clear search</a>' in html
    page = client.get("/").text
    assert "Veggie Chili" in page and 'value=""' in page and " checked" not in page


def test_empty_book_invites_adding(client):
    page = client.get("/").text
    assert "No recipes yet" in page and "Cook this tonight" not in page


def test_shell_has_landmarks_and_no_dead_links(client):
    page = client.get("/").text
    for tag in ("<aside", "<header", "<nav", "<main", "<section"):
        assert tag in page
    assert page.count("<h1") == 1 and 'href="#"' not in page

