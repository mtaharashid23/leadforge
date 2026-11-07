"""Polite, SSRF-safe crawl of one business website (homepage + a few contact-ish pages)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx

from leadforge.common.http import USER_AGENT, is_public_host, is_public_ip
from leadforge.enrich import robots
from leadforge.enrich.extract import Extracted, extract

MAX_PAGES = 4
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10.0
MAX_HOPS = 5
MIN_INTERVAL = 1.0

Status = Literal["ok", "robots_disallowed", "unreachable", "blocked", "not_html"]

_last_hit: dict[str, float] = {}
_lock = threading.Lock()


@dataclass
class HomePage:
    """What the audit + tech detector need from the homepage response (kept in memory only)."""

    html: str
    headers: dict[str, str]
    cookies: set[str]
    ttfb_ms: int
    page_bytes: int


@dataclass
class CrawlResult:
    pages: list[str] = field(default_factory=list)
    extracted: Extracted = field(default_factory=Extracted)
    status: Status = "unreachable"
    final_url: str | None = None
    home: HomePage | None = None
    careers: tuple[str, str] | None = None  # (url, html) of the one careers page opened, for hiring signals


class _Fail(Exception):
    def __init__(self, status: Status):
        self.status = status


def _throttle(host: str, interval: float, sleep: Callable[[float], None], monotonic: Callable[[], float]) -> None:
    if interval <= 0:
        return
    with _lock:
        wait = _last_hit.get(host, -1e18) + interval - monotonic()
        if wait > 0:
            sleep(wait)
        _last_hit[host] = monotonic()


def _peer_is_public(resp: httpx.Response) -> bool:
    """Check the IP the connection really went to; None (mock transports) passes."""
    stream = resp.extensions.get("network_stream")
    addr = stream.get_extra_info("server_addr") if stream is not None else None
    return addr is None or is_public_ip(str(addr[0]))


def _read_capped(resp: httpx.Response) -> bytes:
    buf = bytearray()
    for chunk in resp.iter_bytes():
        buf += chunk
        if len(buf) >= MAX_BYTES:
            return bytes(buf[:MAX_BYTES])
    return bytes(buf)


def crawl_site(
    url: str,
    region: str | None,
    *,
    transport: httpx.BaseTransport | None = None,
    min_interval: float = MIN_INTERVAL,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> CrawlResult:
    if "://" not in url:
        url = "https://" + url
    result = CrawlResult()

    with httpx.Client(
        transport=transport,
        follow_redirects=False,
        timeout=httpx.Timeout(TIMEOUT),
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"},
    ) as client:

        meta: dict = {}

        def fetch(target: str, *, html_only: bool, check_robots: bool) -> tuple[str, str, int]:
            """Return (final_url, body, status_code); every hop is validated. Raises _Fail.
            The last response's headers, cookies, time-to-headers and size land in `meta`."""
            current = target
            for _ in range(MAX_HOPS + 1):
                sp = urlsplit(current)
                if sp.scheme not in ("http", "https") or not sp.hostname:
                    raise _Fail("unreachable")
                if not is_public_host(sp.hostname):
                    raise _Fail("unreachable")
                if check_robots and not robots.allowed(current, robots_fetcher):
                    raise _Fail("robots_disallowed")
                _throttle(sp.hostname, min_interval, sleep, monotonic)
                started = time.monotonic()
                try:
                    with client.stream("GET", current) as resp:
                        ttfb_ms = int((time.monotonic() - started) * 1000)
                        if not _peer_is_public(resp):
                            raise _Fail("unreachable")  # DNS changed between our check and the connect
                        code = resp.status_code
                        if code in (301, 302, 303, 307, 308):
                            loc = resp.headers.get("location")
                            if not loc:
                                raise _Fail("unreachable")
                            current = urljoin(current, loc)
                            continue
                        if code in (403, 429):
                            raise _Fail("blocked")
                        if code >= 400:
                            if html_only:
                                raise _Fail("unreachable")
                            return current, "", code
                        ctype = resp.headers.get("content-type", "").lower()
                        if html_only and "text/html" not in ctype and "application/xhtml" not in ctype:
                            raise _Fail("not_html")
                        raw = _read_capped(resp)
                        enc = resp.encoding or "utf-8"
                        meta.update(headers={k.lower(): v for k, v in resp.headers.items()},
                                    cookies={c.split("=", 1)[0].strip() for c in resp.headers.get_list("set-cookie")},
                                    ttfb_ms=ttfb_ms, page_bytes=len(raw))
                except _Fail:
                    raise
                except (httpx.HTTPError, httpx.InvalidURL, ValueError):  # InvalidURL is not an HTTPError
                    raise _Fail("unreachable")
                return current, raw.decode(enc, errors="replace"), code
            raise _Fail("unreachable")  # redirect loop / too many hops

        def robots_fetcher(robots_url: str) -> tuple[int, str]:
            # Same guard as pages; never consults robots recursively.
            _, body, code = fetch(robots_url, html_only=False, check_robots=False)
            return code, body

        try:
            final, body, _ = fetch(url, html_only=True, check_robots=True)
        except _Fail as f:
            result.status = f.status
            return result

        result.status = "ok"
        result.final_url = final
        result.pages.append(final)
        result.home = HomePage(html=body, headers=meta.get("headers", {}), cookies=meta.get("cookies", set()),
                               ttfb_ms=meta.get("ttfb_ms", 0), page_bytes=meta.get("page_bytes", len(body)))
        first = extract(body, final, region)
        result.extracted.merge(first)

        queue = [u for u in first.contact_links if u != final]
        seen = {final}
        blocked = False
        while queue and len(result.pages) < MAX_PAGES:
            nxt = queue.pop(0)
            if nxt in seen:
                continue
            seen.add(nxt)
            try:
                page_url, page_body, _ = fetch(nxt, html_only=True, check_robots=True)
            except _Fail as f:
                if f.status == "blocked":
                    blocked = True
                    break  # stop hitting a host that is pushing back; keep what we have
                continue
            if page_url in result.pages:
                continue
            result.pages.append(page_url)
            result.extracted.merge(extract(page_body, page_url, region))

        # One careers/jobs page on top of the contact pages (hiring signals): the first that answers, and at
        # most two tries, so a homepage listing many dead or PDF vacancy links costs little.
        for link in [] if blocked else result.extracted.careers_links[:2]:
            if link in seen:
                continue
            seen.add(link)
            try:
                page_url, page_body, _ = fetch(link, html_only=True, check_robots=True)
            except _Fail as f:
                if f.status == "blocked":
                    break
                continue
            if page_url not in result.pages:
                result.pages.append(page_url)
            result.careers = (page_url, page_body)
            result.extracted.merge(extract(page_body, page_url, region))
            break
        return result
