"""Recipe photos. Downloads and the AI service are faked; nothing reaches the internet."""
import base64
import io
import json
import re
import urllib.error

import pytest

from app import photo_ai, ui
from app.page_fetch import FetchError
from app.recipe_parse import parse_recipe

JPEG = b"\xff\xd8\xff" + b"page photo"
AI_JPEG = b"\xff\xd8\xff" + b"ai photo"
HTMX = {"HX-Request": "true"}


def page(**extra):
    data = {"@type": "Recipe", "name": "Toast", "recipeIngredient": ["2 slices bread"],
            "recipeInstructions": "Toast the bread.", **extra}
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


@pytest.fixture
def ai(monkeypatch):
    calls = []
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "secret")
    monkeypatch.setattr(photo_ai, "generate", lambda *recipe: calls.append(recipe) or AI_JPEG)
    return calls


def do_import(client, monkeypatch, html, image=JPEG):
    asked = []

    def fetch_image(url):
        asked.append(url)
        if isinstance(image, Exception):
            raise image
        return image

    monkeypatch.setattr(ui, "fetch_page", lambda url: (url, html))
    monkeypatch.setattr(ui, "fetch_image", fetch_image)
    text = client.post("/r/new/import", data={"url": "https://a.example/toast"}, headers=HTMX).text
    found = re.search(r'name="photo_token" value="([^"]+)"', text)
    return text, found and found.group(1), asked


def save(client, token, path="/r/new", **extra):
    response = client.post(path, data={"title": "Toast", "photo_token": token or "", **extra}, follow_redirects=False)
    return response.headers["location"]


@pytest.mark.parametrize("image,expected", [
    ("/i.jpg", "https://a.example/i.jpg"),
    (["https://cdn.example/1.jpg", "https://cdn.example/2.jpg"], "https://cdn.example/1.jpg"),
    ({"@type": "ImageObject", "url": "https://cdn.example/o.jpg"}, "https://cdn.example/o.jpg"),
])
def test_page_photo_is_imported_and_saved(client, monkeypatch, ai, image, expected):
    text, token, asked = do_import(client, monkeypatch, page(image=image))
    assert asked == [expected] and ai == []
    assert "AI-generated" not in text
    recipe = save(client, token)
    assert f"/photo/{token}" in client.get(recipe).text
    assert f"/photo/{token}" in client.get("/").text
    served = client.get(f"/photo/{token}")
    assert served.content == JPEG and served.headers["content-type"] == "image/jpeg"


def test_social_image_is_used_when_the_recipe_data_has_none():
    html = '<meta property="og:image" content="https://cdn.example/og.jpg">' + page()
    assert parse_recipe(html)["image_url"] == "https://cdn.example/og.jpg"


@pytest.mark.parametrize("html,image", [
    (page(), JPEG),
    (page(image="https://cdn.example/x.jpg"), FetchError("refused")),
    (page(image="https://cdn.example/x.jpg"), b"<svg onload=alert(1)>"),
])
def test_ai_photo_when_the_page_has_no_usable_one(client, monkeypatch, ai, html, image):
    text, token, _ = do_import(client, monkeypatch, html, image)
    assert ai == [("Toast", "2 slices bread", "Toast the bread.")]
    assert "AI-generated photo" in text and "Try another" in text
    recipe = save(client, token)
    assert "AI-generated photo" in client.get(recipe).text


def test_without_ai_settings_the_import_still_works(client, monkeypatch):
    text, token, _ = do_import(client, monkeypatch, page())
    assert token is None and "get a photo from that page" in text and 'value="Toast"' in text


def test_ai_failure_shows_why(client, monkeypatch, ai):
    def fail(*recipe):
        raise photo_ai.PhotoError("Today's free AI photo allowance is used up.")

    monkeypatch.setattr(photo_ai, "generate", fail)
    text, token, _ = do_import(client, monkeypatch, page())
    assert token is None and "allowance is used up" in text


def test_try_another_replaces_the_picture(client, monkeypatch, ai):
    _, token, _ = do_import(client, monkeypatch, page())
    text = client.post("/r/new/photo", data={"title": "Toast", "photo_token": token}, headers=HTMX).text
    assert re.search(r'value="([^"]+)"', text).group(1) != token


def test_remove_replace_keep_and_delete(client, monkeypatch, ai):
    _, token, _ = do_import(client, monkeypatch, page(image="/i.jpg"))
    recipe = save(client, token)
    save(client, token, f"{recipe}/edit")  # an ordinary edit keeps it
    assert client.get(f"/photo/{token}").status_code == 200
    save(client, token, f"{recipe}/edit", remove_photo="1")
    assert client.get(f"/photo/{token}").status_code == 404

    _, token, _ = do_import(client, monkeypatch, page(image="/i.jpg"))
    recipe = save(client, token)
    client.post(f"{recipe}/delete")
    assert client.get(f"/photo/{token}").status_code == 404


def test_a_saved_photo_cannot_be_moved_to_another_recipe(client, monkeypatch, ai):
    _, token, _ = do_import(client, monkeypatch, page(image="/i.jpg"))
    first, second = save(client, token), save(client, token)
    assert token in client.get(first).text and token not in client.get(second).text


def test_the_prompt_is_built_from_the_recipe_and_capped():
    prompt = photo_ai.prompt_for("Stew", "1 lb beef\n2 carrots", "Simmer. " * 600)
    assert "Stew" in prompt and "1 lb beef, 2 carrots" in prompt and len(prompt) == 2048


def test_generate_reads_the_service_reply(monkeypatch):
    sent = []
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_AI_TOKEN", "secret")
    reply = json.dumps({"result": {"image": base64.b64encode(AI_JPEG).decode()}}).encode()
    monkeypatch.setattr(photo_ai.urllib.request, "urlopen",
                        lambda request, timeout: sent.append(request) or io.BytesIO(reply))
    assert photo_ai.generate("Toast", "bread", "toast") == AI_JPEG
    assert sent[0].full_url.startswith("https://api.cloudflare.com/client/v4/accounts/acct/ai/run/")

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(photo_ai.urllib.request, "urlopen", refuse)
    with pytest.raises(photo_ai.PhotoError, match="token"):
        photo_ai.generate("Toast", "bread", "toast")
