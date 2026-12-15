from conftest import make_recipe


def test_foreign_origin_is_blocked(client):
    rid = make_recipe(client)
    response = client.post(f"/r/{rid}/delete", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403  # cross-site request forgery (CSRF) defense
    assert client.get(f"/recipes/{rid}").status_code == 200  # recipe survived


def test_same_origin_is_allowed(client):
    rid = make_recipe(client)
    response = client.post(
        f"/r/{rid}/delete", headers={"Origin": "http://testserver"}, follow_redirects=False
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
