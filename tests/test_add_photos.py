"""The command that adds photos to recipes saved without one. Nothing reaches the internet."""
import pytest

from app import add_photos, photo_ai
from app.db import get_conn
from app.page_fetch import FetchError
from tests.conftest import make_recipe

PAGE_JPEG = b"\xff\xd8\xff" + b"page photo"
AI_JPEG = b"\xff\xd8\xff" + b"ai photo"
PAGE = ('<script type="application/ld+json">{"@type":"Recipe","name":"Toast",'
        '"recipeIngredient":["bread"],"recipeInstructions":"Toast it.","image":"/toast.jpg"}</script>')


@pytest.fixture
def services(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "secret")
    monkeypatch.setattr(photo_ai, "generate", lambda *recipe: AI_JPEG)
    monkeypatch.setattr(add_photos, "fetch_page", lambda url: (url, PAGE))
    monkeypatch.setattr(add_photos, "fetch_image", lambda url: PAGE_JPEG)


def saved() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT recipe_id, data, ai_generated FROM recipe_photos WHERE recipe_id IS NOT NULL")
        return {r["recipe_id"]: (bytes(r["data"]), r["ai_generated"]) for r in rows.fetchall()}


def test_page_photo_when_linked_and_ai_otherwise(client, services):
    linked = make_recipe(client, source_url="https://a.example/toast")
    typed = make_recipe(client)
    add_photos.main(["--apply"])
    assert saved() == {linked: (PAGE_JPEG, False), typed: (AI_JPEG, True)}


def test_ai_when_the_page_cannot_be_fetched(client, services, monkeypatch):
    def refuse(url):
        raise FetchError("no")

    monkeypatch.setattr(add_photos, "fetch_page", refuse)
    linked = make_recipe(client, source_url="https://a.example/toast")
    add_photos.main(["--apply"])
    assert saved() == {linked: (AI_JPEG, True)}


def test_running_again_changes_nothing(client, services, monkeypatch):
    rid = make_recipe(client)
    add_photos.main(["--apply"])
    monkeypatch.setattr(photo_ai, "generate", lambda *recipe: pytest.fail("made a second photo"))
    add_photos.main(["--apply"])
    assert saved() == {rid: (AI_JPEG, True)}


def test_only_the_named_recipes(client, services):
    make_recipe(client)
    second = make_recipe(client)
    add_photos.main(["--apply", "--id", str(second)])
    assert list(saved()) == [second]


def test_dry_run_writes_and_fetches_nothing(client, services, monkeypatch, capsys):
    monkeypatch.setattr(photo_ai, "generate", lambda *recipe: pytest.fail("called the AI"))
    monkeypatch.setattr(add_photos, "fetch_page", lambda url: pytest.fail("fetched a page"))
    make_recipe(client, source_url="https://a.example/toast")
    add_photos.main(["--dry-run"])
    assert saved() == {}
    assert "page photo, else AI" in capsys.readouterr().out


def test_stops_after_three_failures_in_a_row(client, services, monkeypatch, capsys):
    calls = []

    def used_up(*recipe):
        calls.append(recipe)
        raise photo_ai.PhotoError("Today's free AI photo allowance is used up.")

    monkeypatch.setattr(photo_ai, "generate", used_up)
    for _ in range(5):
        make_recipe(client)
    add_photos.main(["--apply"])
    assert len(calls) == 3
    assert "Stopping" in capsys.readouterr().out


def test_edit_page_offers_another_ai_photo(client, services):
    rid = make_recipe(client)
    add_photos.main(["--apply"])
    assert "Try another AI photo" in client.get(f"/r/{rid}/edit").text
