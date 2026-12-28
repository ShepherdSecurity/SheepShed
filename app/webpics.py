"""Product pictures from web pages. Only public https sites, with size and time limits, and only real pictures."""
import hashlib
import ipaddress
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from app.photos import BadPhoto, shrink

PAGE_BYTES, PICTURE_BYTES = 3_000_000, 10_000_000
SECONDS, REDIRECTS = 8, 4
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SheepShed/1.0; small parts inventory)", "Accept-Language": "en-US,en;q=0.8"}


class Refused(Exception):
    pass


def public_address(host: str, resolve=socket.getaddrinfo) -> str:
    """The address to connect to. Refuses a name if ANY of its addresses is private, local or otherwise not public."""
    try:
        found = {x[4][0] for x in resolve(host, 443, type=socket.SOCK_STREAM)}
    except OSError as e:
        raise Refused(f"no such site: {host}") from e
    good = []
    for a in found:
        ip = ipaddress.ip_address(a.split("%")[0])
        inner = getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
        if ip.version == 6 and ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        for one in filter(None, (ip, inner)):
            if not one.is_global or one.is_multicast or one.is_reserved:
                raise Refused(f"not a public address: {host}")
        good.append(ip)
    if not good:
        raise Refused(f"no such site: {host}")
    return str(sorted(good, key=lambda x: x.version)[0])


def fetch(url: str, limit: int, kinds: tuple, transport=None, resolve=socket.getaddrinfo) -> tuple:
    """(final url, body). Connects to the very address that was checked, and checks again after every redirect."""
    stop = time.monotonic() + SECONDS
    with httpx.Client(transport=transport, trust_env=False, timeout=5, follow_redirects=False) as client:
        for _ in range(REDIRECTS + 1):
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
                raise Refused("only plain https addresses")
            ip = public_address(u.hostname, resolve)
            target = httpx.URL(url).copy_with(host=ip, fragment=None)
            with client.stream("GET", target, headers={**HEADERS, "Host": u.hostname}, extensions={"sni_hostname": u.hostname}) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200 or not r.headers.get("content-type", "").lower().startswith(kinds):
                    raise Refused(f"no use: {r.status_code} {r.headers.get('content-type', '')}")
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > limit or time.monotonic() > stop:
                        raise Refused("too big or too slow")
                return url, bytes(body)
    raise Refused("too many redirects")


class _Finder(HTMLParser):
    """The page's own idea of its main picture: product data first, then the picture it offers for sharing."""
    def __init__(self):
        super().__init__()
        self.product, self.shared, self._data = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "og:image:secure_url", "twitter:image") and a.get("content"):
            self.shared.append(a["content"])
        elif tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._data = ""

    def handle_data(self, data):
        if self._data is not None:
            self._data += data

    def handle_endtag(self, tag):
        if tag == "script" and self._data is not None:
            try:
                self._walk(json.loads(self._data), 0)
            except ValueError:
                pass
            self._data = None

    def _walk(self, x, depth):
        if depth > 6:
            return
        if isinstance(x, list):
            for y in x[:50]:
                self._walk(y, depth + 1)
        elif isinstance(x, dict):
            kind = x.get("@type")
            if "Product" in (kind if isinstance(kind, list) else [kind]):
                pics = x.get("image")
                for p in pics if isinstance(pics, list) else [pics]:
                    p = p.get("url") or p.get("contentUrl") if isinstance(p, dict) else p
                    if isinstance(p, str):
                        self.product.append(p)
            for y in x.values():
                if isinstance(y, (dict, list)):
                    self._walk(y, depth + 1)


def picture_links(html: str) -> list:
    f = _Finder()
    f.feed(html)
    return list(dict.fromkeys(f.product + f.shared))


def picture_from(page: str, get=fetch):
    """{"site", "full"} for one page, or None. Anything that goes wrong just means no picture from there."""
    try:
        base, body = get(page, PAGE_BYTES, ("text/html", "application/xhtml"))
        for link in picture_links(body.decode("utf-8", "replace"))[:3]:
            try:
                _, data = get(urljoin(base, link), PICTURE_BYTES, ("image/",))
                full, _ = shrink(data, smallest=200)
                return {"site": urlsplit(base).hostname.removeprefix("www."), "full": full}
            except (Refused, BadPhoto, httpx.HTTPError, httpx.InvalidURL, ValueError):
                continue
    except (Refused, httpx.HTTPError, httpx.InvalidURL, ValueError):
        pass
    return None


def pictures(pages: list, want: int = 3, get=fetch) -> list:
    """Up to `want` different pictures, in the order the pages were given."""
    if not pages:
        return []
    out, seen = [], set()
    with ThreadPoolExecutor(6) as pool:
        for p in pool.map(lambda page: picture_from(page, get), pages[:6]):
            key = p and hashlib.sha256(p["full"]).digest()
            if p and key not in seen and len(out) < want:
                seen.add(key)
                out.append(p)
    return out
