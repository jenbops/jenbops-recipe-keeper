"""Download a web page or picture from an address a person typed, without reaching private networks.

The host name is resolved once, every address it has is checked, and the connection goes to
the checked address itself, so a second name lookup can never swap in a private one (DNS
rebinding). Redirects are followed by hand and checked the same way. Page bodies are never logged.
"""
import http.client
import ipaddress
import socket
import ssl
import threading
import time
import zlib
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

USER_AGENT = "RecipeKeeper/1.0 (personal use)"
TIMEOUT = 10.0  # seconds for the whole download, redirects included
MAX_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3

_PAGE_TYPES = ("text/html", "application/xhtml+xml")
_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")

_PORTS = {"http": 80, "https": 443}
_BLOCKED_NAMES = {"localhost", "db", "web", "cloudflared", "test"}
# IPv6 ranges that carry an IPv4 address inside them, which could be a private one
_TUNNELS = tuple(ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32"))


class FetchError(Exception):
    """The page could not be downloaded. The message is safe to show on screen."""


class BlockedAddress(FetchError):
    pass


def _check_url(url: str):
    """Return (scheme, host, port, path with query) or raise."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise FetchError("That doesn't look like a web address.")
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise FetchError("That doesn't look like a web address.")
    scheme = parts.scheme.lower()
    if scheme not in _PORTS:
        raise FetchError("Only web addresses starting with http or https can be imported.")
    if not host or parts.username is not None or parts.password is not None:
        raise FetchError("That doesn't look like a web address.")
    if port not in (None, _PORTS[scheme]):
        raise BlockedAddress("Addresses with a custom port can't be imported.")
    try:
        host = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise FetchError("That doesn't look like a web address.")
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parts.query:
        path += "?" + quote(parts.query, safe="/?%:@!$&'()*+,;=-._~[]")
    return scheme, host, _PORTS[scheme], path


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif any(ip in net for net in _TUNNELS):
            return False
    return ip.is_global and not ip.is_multicast


def _resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def safe_address(host: str, port: int) -> str:
    """One checked IP address for the host. Refused if ANY of its addresses is not public."""
    if host in _BLOCKED_NAMES or host.endswith((".localhost", ".local", ".internal")):
        raise BlockedAddress("That address is on a private network, so it can't be imported.")
    try:
        addresses = _resolve(host, port)
    except (OSError, UnicodeError):
        raise FetchError("Couldn't find that website. Check the address.")
    if not addresses or not all(_is_public(a) for a in addresses):
        raise BlockedAddress("That address is on a private network, so it can't be imported.")
    return addresses[0]


def _connect(address: str, port: int, timeout: float) -> socket.socket:
    return socket.create_connection((address, port), timeout=timeout)


def _tls_context() -> ssl.SSLContext:
    return ssl.create_default_context()


class _Pinned(http.client.HTTPConnection):
    """Connects to the checked address; the Host header and certificate still use the name."""

    def __init__(self, host, address, port, tls, timeout):
        super().__init__(host, port, timeout=timeout)
        self.default_port = port  # keeps ":443" out of the Host header
        self._address, self._tls = address, tls

    def connect(self):
        self.sock = _connect(self._address, self.port, self.timeout)
        if self._tls:
            self.sock = _tls_context().wrap_socket(self.sock, server_hostname=self.host)


def _shutdown(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise FetchError("The website took too long to answer.")
    return left


def _read_body(response, deadline: float, limit: int) -> bytes:
    encoding = (response.getheader("Content-Encoding") or "identity").lower()
    if encoding not in ("identity", "gzip"):
        raise FetchError("The website sent the page in a format that can't be read.")
    unzip = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    body, received = bytearray(), 0
    while True:
        _remaining(deadline)
        chunk = response.read1(65536)
        if not chunk:
            break
        received += len(chunk)
        body += unzip.decompress(chunk, limit + 1 - len(body)) if unzip else chunk
        if received > limit or len(body) > limit:
            raise FetchError("That page is too large to import.")
    if response.length:  # the server promised more than it sent
        raise FetchError("The download was cut off. Try again.")
    return bytes(body)


def _request(url: str, deadline: float, types: tuple, limit: int):
    """One request, no redirect following. Returns (status, redirect target, (charset, body))."""
    scheme, host, port, path = _check_url(url)
    address = safe_address(host, port)
    connection = _Pinned(host, address, port, scheme == "https", _remaining(deadline))
    watchdog = None
    try:
        connection.connect()
        # a per-read timeout can't stop a server that drips bytes; this enforces the total
        watchdog = threading.Timer(_remaining(deadline), _shutdown, [connection.sock])
        watchdog.start()
        connection.request("GET", path, headers={
            "User-Agent": USER_AGENT,
            "Accept": ",".join(types),
            "Accept-Encoding": "identity",
            "Connection": "close",
        })
        response = connection.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return response.status, response.getheader("Location"), None
        if response.status != 200:
            _remaining(deadline)
            raise FetchError(f"The website refused the request (error {response.status}).")
        if response.headers.get_content_type() not in types:
            raise FetchError("That address isn't a web page.")
        body = _read_body(response, deadline, limit)
        _remaining(deadline)
        return 200, None, (response.headers.get_content_charset(), body)
    except FetchError:
        raise
    except (OSError, http.client.HTTPException, zlib.error, ValueError):
        _remaining(deadline)  # a timeout gets the clearer message
        raise FetchError("Couldn't connect to that website.")
    finally:
        if watchdog:
            watchdog.cancel()
        connection.close()


def _follow(url: str, timeout: float, types: tuple, limit: int):
    url = url.strip()
    deadline = time.monotonic() + timeout
    for _ in range(MAX_REDIRECTS + 1):
        status, location, content = _request(url, deadline, types, limit)
        if status == 200:
            return url, content
        if not location:
            raise FetchError("The website sent a redirect with no address.")
        url = urljoin(url, location)
    raise FetchError("The website redirected too many times.")


def fetch_page(url: str, timeout: float = TIMEOUT) -> tuple[str, str]:
    """Return (final address, page text). Raises FetchError."""
    url, (charset, body) = _follow(url, timeout, _PAGE_TYPES, MAX_BYTES)
    try:
        return url, body.decode(charset or "utf-8", errors="replace")
    except LookupError:  # a character set Python doesn't know
        return url, body.decode("utf-8", errors="replace")


def fetch_image(url: str, timeout: float = TIMEOUT) -> bytes:
    """Return a picture's bytes, with the same address checks as a page."""
    return _follow(url, timeout, _IMAGE_TYPES, MAX_IMAGE_BYTES)[1][1]


def strip_tracking(url: str) -> str:
    """Drop utm_* parameters before the link is saved."""
    parts = urlsplit(url.strip())
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in query if not k.lower().startswith("utm_")]
    if len(kept) == len(query):
        return url.strip()
    return urlunsplit(parts._replace(query=urlencode(kept)))
