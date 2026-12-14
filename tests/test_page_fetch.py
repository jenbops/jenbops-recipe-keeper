"""No test here reaches the internet: names resolve from a table, and every
connection is redirected to a small server on this machine."""
import gzip
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import page_fetch
from app.page_fetch import BlockedAddress, FetchError, fetch_page, safe_address, strip_tracking

PUBLIC = "93.184.216.34"
NAMES = {"good.example": [PUBLIC], "other.example": [PUBLIC], "sneaky.example": ["192.168.1.5"],
         "mixed.example": [PUBLIC, "127.0.0.1"]}


class Handler(BaseHTTPRequestHandler):
    routes: dict = {}
    seen: list = []

    def do_GET(self):
        Handler.seen.append((self.path, self.headers["Host"], self.headers["User-Agent"]))
        status, headers, body, delay = Handler.routes[self.path]
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        try:
            for byte_group in (body if delay else [body]):
                time.sleep(delay)
                self.wfile.write(byte_group)
                self.wfile.flush()
        except OSError:
            pass

    def log_message(self, *args):
        pass


def reply(body=b"<html>ok</html>", status=200, kind="text/html; charset=utf-8", delay=0, **headers):
    return status, {"Content-Type": kind, **{k.replace("_", "-"): v for k, v in headers.items()}}, body, delay


@pytest.fixture(autouse=True)
def fake_network(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.routes, Handler.seen, connected = {}, [], []

    def resolve(host, port):
        if host in NAMES:
            return NAMES[host]
        if host.replace(".", "").isdigit() or ":" in host:
            return [host]
        raise socket.gaierror("unknown")

    def connect(address, port, timeout):
        connected.append(address)
        return socket.create_connection(server.server_address, timeout=timeout)

    monkeypatch.setattr(page_fetch, "_resolve", resolve)
    monkeypatch.setattr(page_fetch, "_connect", connect)
    yield connected
    server.shutdown()
    server.server_close()


def test_fetches_from_the_checked_address(fake_network):
    Handler.routes["/r?a=1"] = reply()
    assert fetch_page("http://good.example/r?a=1") == ("http://good.example/r?a=1", "<html>ok</html>")
    assert fake_network == [PUBLIC]
    assert Handler.seen == [("/r?a=1", "good.example", "RecipeKeeper/1.0 (personal use)")]


def test_name_is_looked_up_once_so_it_cannot_change(monkeypatch, fake_network):
    answers = iter([[PUBLIC], ["127.0.0.1"]])
    monkeypatch.setattr(page_fetch, "_resolve", lambda host, port: next(answers))
    Handler.routes["/"] = reply()
    fetch_page("http://good.example/")
    assert fake_network == [PUBLIC]


def test_https_checks_the_certificate_against_the_name(monkeypatch, fake_network):
    names = []

    class Context:
        def wrap_socket(self, sock, server_hostname):
            names.append(server_hostname)
            return sock

    monkeypatch.setattr(page_fetch, "_tls_context", Context)
    Handler.routes["/"] = reply()
    fetch_page("https://good.example/")
    assert names == ["good.example"] and fake_network == [PUBLIC]
    assert Handler.seen[0][1] == "good.example"


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "172.18.0.2", "192.168.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
    "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::",
])
def test_private_addresses_are_refused(address):
    with pytest.raises(BlockedAddress):
        safe_address(address, 80)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://10.0.0.1/", "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/", "http://sneaky.example/", "http://mixed.example/", "http://db/",
    "http://cloudflared/", "http://LOCALHOST./", "http://good.example:5432/",
])
def test_private_targets_are_never_connected(url, fake_network):
    with pytest.raises(BlockedAddress):
        fetch_page(url)
    assert fake_network == []


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://good.example/", "gopher://good.example/", "good.example/recipe",
    "http://user:pw@good.example/", "http://", "http://good.example/a b", "http://[bad",
    "http://nowhere.example/",
])
def test_bad_addresses_give_a_message(url, fake_network):
    with pytest.raises(FetchError):
        fetch_page(url)
    assert fake_network == []


@pytest.mark.parametrize("target", [
    "http://127.0.0.1/", "http://sneaky.example/", "http://169.254.169.254/", "file:///etc/passwd",
])
def test_redirect_to_private_target_is_refused(target, fake_network):
    Handler.routes["/"] = reply(status=302, Location=target)
    with pytest.raises(FetchError):
        fetch_page("http://good.example/")
    assert fake_network == [PUBLIC]


def test_three_redirects_are_followed_and_four_are_not():
    for n in range(4):
        Handler.routes[f"/{n}"] = reply(status=301, Location=f"/{n + 1}")
    Handler.routes["/4"] = reply()
    assert fetch_page("http://good.example/1")[0] == "http://good.example/4"
    with pytest.raises(FetchError, match="too many"):
        fetch_page("http://good.example/0")


@pytest.mark.parametrize("response,message", [
    (reply(status=403), "refused"),
    (reply(kind="application/pdf"), "isn't a web page"),
    (reply(b"x" * (page_fetch.MAX_BYTES + 1)), "too large"),
    (reply(gzip.compress(b"x" * (page_fetch.MAX_BYTES * 3)), Content_Encoding="gzip"), "too large"),
    (reply(Content_Length="500"), "cut off"),
    (reply(Content_Encoding="br"), "can't be read"),
])
def test_unusable_responses(response, message):
    Handler.routes["/"] = response
    with pytest.raises(FetchError, match=message):
        fetch_page("http://good.example/")


def test_gzip_page_is_read():
    Handler.routes["/"] = reply(gzip.compress(b"<html>ok</html>"), Content_Encoding="gzip")
    assert fetch_page("http://good.example/")[1] == "<html>ok</html>"


@pytest.mark.parametrize("body,delay", [([b"late"], 2), ([b"x"] * 40, 0.1)])
def test_slow_server_is_cut_off_at_the_total_time_limit(body, delay):
    Handler.routes["/"] = reply(body, delay=delay)
    started = time.monotonic()
    with pytest.raises(FetchError, match="too long"):
        fetch_page("http://good.example/", timeout=0.5)
    assert time.monotonic() - started < 1.5


def test_strip_tracking():
    assert strip_tracking("https://a.example/r?id=2&utm_source=x&UTM_medium=y#top") == "https://a.example/r?id=2#top"
    assert strip_tracking("https://a.example/r?b=%20x") == "https://a.example/r?b=%20x"


def test_pictures_use_the_same_checks(fake_network):
    Handler.routes["/p.jpg"] = reply(b"\xff\xd8\xffdata", kind="image/jpeg")
    assert page_fetch.fetch_image("http://good.example/p.jpg") == b"\xff\xd8\xffdata"
    with pytest.raises(BlockedAddress):
        page_fetch.fetch_image("http://sneaky.example/p.jpg")
    Handler.routes["/big.jpg"] = reply(b"x" * (page_fetch.MAX_IMAGE_BYTES + 1), kind="image/jpeg")
    with pytest.raises(FetchError, match="too large"):
        page_fetch.fetch_image("http://good.example/big.jpg")
