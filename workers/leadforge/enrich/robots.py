"""robots.txt decisions, cached per host. The caller supplies the (SSRF-guarded) fetcher."""

from __future__ import annotations

import time
from collections.abc import Callable
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit

TOKEN = "LeadForge"
TTL_SECONDS = 24 * 3600

# fetcher(robots_url) -> (status_code, text). May raise; a failure to fetch means "no robots".
Fetcher = Callable[[str], tuple[int, str]]

_cache: dict[str, tuple[float, RobotFileParser | bool]] = {}


def clear_cache() -> None:
    _cache.clear()


def allowed(url: str, fetcher: Fetcher, now: float | None = None) -> bool:
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    t = time.monotonic() if now is None else now
    hit = _cache.get(origin)
    if hit is None or t - hit[0] > TTL_SECONDS:
        hit = (t, _load(origin, fetcher))
        _cache[origin] = hit
    rules = hit[1]
    if isinstance(rules, bool):
        return rules
    return rules.can_fetch(TOKEN, url)


def _load(origin: str, fetcher: Fetcher) -> RobotFileParser | bool:
    try:
        status, text = fetcher(origin + "/robots.txt")
    except Exception:
        return True  # unreachable robots.txt is treated as absent
    if status >= 500:
        return False  # RFC 9309: server error means assume complete disallow
    if status >= 400:
        return True
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    return rp
