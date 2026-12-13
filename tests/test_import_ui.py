"""The Add recipe page's import box. The download is faked; nothing reaches the internet."""
from pathlib import Path

import pytest

from app import ui

PAGE = (Path(__file__).parent / "fixtures" / "colcannon.html").read_text()
LINK = "https://everydaymeal.com/recipes/colcannon?utm_source=x"
HTMX = {"HX-Request": "true"}


def serve(monkeypatch, page):
    monkeypatch.setattr(ui, "fetch_page", lambda url: (url, page))


def test_new_page_has_the_import_box_and_edit_page_does_not(client):
    assert "Import from link" in client.get("/r/new").text
    rid = client.post("/r/new", data={"title": "Soup"}, follow_redirects=False).headers["location"]
    edit = client.get(f"{rid}/edit").text
    assert "Import from link" not in edit and f'action="{rid}/edit"' in edit


@pytest.mark.parametrize("headers", [HTMX, {}])
def test_import_fills_the_form_without_saving(client, monkeypatch, headers):
    serve(monkeypatch, PAGE)
    text = client.post("/r/new/import", data={"url": LINK}, headers=headers).text
    assert 'value="Ham Hock Colcannon with Fried Eggs"' in text
    assert 'value="https://everydaymeal.com/recipes/colcannon"' in text
    assert 'action="/r/new"' in text and "press Save" in text
    assert ('hx-swap-oob="true"' in text) == bool(headers)
    assert client.get("/recipes").json() == []


def test_page_without_a_recipe(client, monkeypatch):
    serve(monkeypatch, "<html>hello</html>")
    text = client.post("/r/new/import", data={"url": LINK}, headers=HTMX).text
    assert "Couldn&#39;t read this page. Paste the recipe text instead." in text
    assert 'id="recipe-form"' not in text  # whatever was typed stays on screen


@pytest.mark.parametrize("url,message", [
    ("not a link", "look like a web address"),
    ("http://127.0.0.1/", "private network"),
    ("file:///etc/passwd", "http or https"),
])
def test_refused_links_show_a_message(client, url, message):
    text = client.post("/r/new/import", data={"url": url}, headers=HTMX).text
    assert message in text and 'id="recipe-form"' not in text


def test_another_website_cannot_trigger_a_download(client, monkeypatch):
    monkeypatch.setattr(ui, "fetch_page", lambda url: pytest.fail("fetched"))
    response = client.post("/r/new/import", data={"url": LINK}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
