from conftest import make_recipe


def test_foreign_origin_is_blocked(client):
    rid = make_recipe(client)
    response = client.post(f"/r/{rid}/delete", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403  # cross-site request forgery (CSRF) defense
    assert client.get(f"/recipes/{rid}").status_code == 200  # recipe survived


def test_same_origin_is_allowed(client):
    rid = make_recipe(client)
    response = client.post(
        f"/r/{rid}/delete", data={"confirm": "delete"},
        headers={"Origin": "http://testserver"}, follow_redirects=False,
    )
    assert response.status_code == 303


def test_security_headers_present(client):
    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"

def test_unexpected_crash_shows_no_internals(monkeypatch):
    from fastapi.testclient import TestClient
    from app import repo
    from app.main import app

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail postgresql://user:pw@db/recipes")

    monkeypatch.setattr(repo, "list_tags", boom)
    response = TestClient(app, raise_server_exceptions=False).get("/tags")
    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong"}
    assert "secret" not in response.text and "Traceback" not in response.text


def test_view_and_search_text_are_never_reflected_unescaped(client):
    payload = '"><script>alert(1)</script>'
    for url in ("/", "/recipes"):
        for param in ("view", "q", "tag"):
            html = client.get(url, params={param: payload}).text
            assert "<script>alert(1)" not in html
    # a real view name is printed from a fixed list, not echoed from the address
    assert "Make next" in client.get("/", params={"view": "next"}).text


def test_delete_needs_the_typed_word_on_the_server(client):
    # A scanner (or script) can skip a browser popup, so the server itself must ask.
    rid = make_recipe(client)
    for data in ({}, {"confirm": ""}, {"confirm": "yes"}, {"confirm": "Delete me"}):
        assert client.post(f"/r/{rid}/delete", data=data).status_code == 400
    assert client.get(f"/recipes/{rid}").status_code == 200  # still there


def test_delete_accepts_the_typed_word_in_any_case(client):
    rid = make_recipe(client)
    response = client.post(f"/r/{rid}/delete", data={"confirm": "  DELETE "}, follow_redirects=False)
    assert response.status_code == 303
    assert client.get(f"/recipes/{rid}").status_code == 404


def test_recipe_page_has_no_delete_form_and_the_confirm_page_does(client):
    rid = make_recipe(client, title="Lemon <b>Cake</b>")
    page = client.get(f"/r/{rid}").text
    assert f'action="/r/{rid}/delete"' not in page  # nothing for a spider to submit here
    assert f'href="/r/{rid}/delete"' in page
    confirm = client.get(f"/r/{rid}/delete")
    assert confirm.status_code == 200
    assert 'name="confirm"' in confirm.text
    assert "Lemon &lt;b&gt;Cake&lt;/b&gt;" in confirm.text  # title is escaped
    assert client.get(f"/recipes/{rid}").status_code == 200  # just looking deletes nothing


def test_confirm_page_for_a_missing_recipe_is_404(client):
    assert client.get("/r/9999/delete").status_code == 404
