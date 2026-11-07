"""Browser-driven Maps search for one grid cell (spec §5.1, §5.4).

Polite and honest by construction: one Playwright Chromium per worker process (each engine = one
browser context for its locale), its own default UA (never spoofed, no stealth), images/fonts/media blocked, 1.5-4 s random wait between navigations, consent
answered with "Reject all". On any block signal the engine stops for good: the current and every
later `search()` return `blocked=True` without navigating. Callers back off; nobody retries here.
"""

from __future__ import annotations

import logging
import random
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, Response, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from leadforge.common.models import SourceRecord

from .grid import Cell
from .parser import decode_body, parse_entries, parse_place, result_entries

log = logging.getLogger(__name__)

RESULT_CAP = 20
BLOCK_STATUSES = frozenset({403, 429, 503})
MAX_EMPTY_IN_A_ROW = 3
SEARCH_RESPONSE_MARK = "/search?tbm=map"
PLACE_RESPONSE_MARK = "/maps/preview/place"
_BLOCKED_RESOURCES = frozenset({"image", "font", "media"})
_REJECT_LABEL = re.compile(r"reject all|alle ablehnen|tout refuser|rechazar todo|rifiuta tutto", re.I)


# Sync Playwright allows one running instance per thread: a second sync_playwright().start() (e.g. a UAE
# engine after a Pakistan one) fails with "Sync API inside the asyncio loop". Engines share these.
_shared_pw: Playwright | None = None
_shared_browser: Browser | None = None


def _browser(headless: bool) -> Browser:
    global _shared_pw, _shared_browser
    if _shared_browser is not None and _shared_browser.is_connected():
        return _shared_browser
    if _shared_pw is None:
        _shared_pw = sync_playwright().start()
    _shared_browser = _shared_pw.chromium.launch(headless=headless)
    return _shared_browser


def shutdown() -> None:
    """Close the shared browser and Playwright (worker exit, or after the last engine is dropped)."""
    global _shared_pw, _shared_browser
    try:
        if _shared_browser is not None:
            _shared_browser.close()
    except PlaywrightError:
        pass
    if _shared_pw is not None:
        _shared_pw.stop()
    _shared_pw = _shared_browser = None


@dataclass
class MapsResult:
    records: list[SourceRecord] = field(default_factory=list)
    capped: bool = False
    blocked: bool = False
    reason: str | None = None


class MapsEngine:
    """`with MapsEngine("en", "pk") as eng: eng.search("dentist", cell)`."""

    def __init__(self, hl: str, gl: str, *, headless: bool = True, response_timeout_s: float = 12.0,
                 jitter_s: tuple[float, float] = (1.5, 4.0)) -> None:
        self.hl = hl
        self.gl = gl
        self.headless = headless
        self.response_timeout_s = response_timeout_s
        self.jitter_s = jitter_s
        self.blocked = False
        self.block_reason: str | None = None
        self.navigations = 0
        self._empty_streak = 0
        self._consent_handled = False
        self._last_nav: float | None = None
        self._ctx: BrowserContext | None = None

    # ------------------------------------------------------------------ lifecycle

    def __enter__(self) -> MapsEngine:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def start(self) -> None:
        if self._ctx is not None:
            return
        self._ctx = _browser(self.headless).new_context(
            locale=f"{self.hl}-{self.gl.upper()}",
            viewport={"width": 1280, "height": 720},
        )
        self._ctx.route("**/*", _route_filter)

    def close(self) -> None:
        """Close this engine's context; the shared browser stays for other locales (see shutdown())."""
        try:
            if self._ctx is not None:
                self._ctx.close()
        except PlaywrightError:
            pass
        self._ctx = None

    # ------------------------------------------------------------------ search

    def url_for(self, query: str, cell: Cell) -> str:
        return (f"https://www.google.com/maps/search/{quote(query, safe='')}/"
                f"@{cell.lat:.6f},{cell.lng:.6f},{cell.zoom}z?hl={quote(self.hl)}&gl={quote(self.gl)}")

    def search(self, query: str, cell: Cell) -> MapsResult:
        if self.blocked:
            return MapsResult(blocked=True, reason=f"session_blocked:{self.block_reason}")
        if self._ctx is None:
            self.start()
        self._polite_wait()
        page = self._ctx.new_page()
        try:
            return self._search_on(page, query, cell)
        finally:
            self._last_nav = time.monotonic()
            try:
                page.close()
            except PlaywrightError:
                pass

    def place_url(self, place_id: str) -> str:
        return f"https://www.google.com/maps/place/?q=place_id:{quote(place_id, safe='')}&hl={quote(self.hl)}&gl={quote(self.gl)}"

    def place(self, place_id: str) -> MapsResult:
        """Full mode: the place page's own details response (`/maps/preview/place`, same layout at d[6]).
        Only what the public page shows is kept: logged-out visitors get Google's limited view, which
        hides reviews, so review counts are never taken from it."""
        if self.blocked:
            return MapsResult(blocked=True, reason=f"session_blocked:{self.block_reason}")
        if self._ctx is None:
            self.start()
        self._polite_wait()
        page = self._ctx.new_page()
        try:
            got = self._capture(page, self.place_url(place_id), PLACE_RESPONSE_MARK)
            if isinstance(got, MapsResult):
                return got
            rec = parse_place(_place_array(decode_body(got)))
            self._empty_streak = 0
            if rec is None:
                return MapsResult(reason="empty_results")
            rec.review_count = None  # hidden in limited view; never extracted
            return MapsResult(records=[rec])
        finally:
            self._last_nav = time.monotonic()
            try:
                page.close()
            except PlaywrightError:
                pass

    def _search_on(self, page: Page, query: str, cell: Cell) -> MapsResult:
        got = self._capture(page, self.url_for(query, cell), SEARCH_RESPONSE_MARK)
        if isinstance(got, MapsResult):
            return got
        entries = result_entries(decode_body(got))
        records = parse_entries(entries) if entries else []
        self._empty_streak = 0  # a real search response arrived, so the session is healthy
        if not records:
            return MapsResult(reason="empty_results")
        return MapsResult(records=records, capped=len(records) >= RESULT_CAP)

    def _capture(self, page: Page, url: str, mark: str) -> str | MapsResult:
        """Load `url` and return the body of the first response whose URL contains `mark`, or a
        MapsResult describing the block/empty outcome."""
        hits: list[Response] = []
        page.on("response", lambda r: hits.append(r) if mark in r.url else None)
        self.navigations += 1
        try:
            doc = page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        except PlaywrightError as exc:
            log.warning("maps navigation failed: %s", exc)
            return self._empty("navigation_error")
        if doc is not None and doc.status in BLOCK_STATUSES:
            return self._block(f"http_{doc.status}")

        if "consent.google." in page.url:
            reason = self._reject_consent(page)
            if reason:
                return self._block(reason)

        deadline = time.monotonic() + self.response_timeout_s
        while not hits and time.monotonic() < deadline and "/sorry/" not in page.url:
            page.wait_for_timeout(250)

        reason = self._block_signal(page, hits)
        if reason:
            return self._block(reason)
        if not hits:
            return self._empty("no_search_response")

        try:
            return hits[0].text()
        except PlaywrightError as exc:
            log.warning("maps body unreadable: %s", exc)
            return self._empty("unreadable_response")

    # ------------------------------------------------------------------ helpers

    def _polite_wait(self) -> None:
        if self._last_nav is None:
            return
        wait = random.uniform(*self.jitter_s) - (time.monotonic() - self._last_nav)
        if wait > 0:
            time.sleep(wait)

    def _reject_consent(self, page: Page) -> str | None:
        """Click the privacy-preserving "Reject all"; a second consent page is a loop (block)."""
        if self._consent_handled:
            return "consent_loop"
        button = page.get_by_role("button", name=_REJECT_LABEL)
        if button.count() == 0:
            return "consent_without_reject_option"  # never accept; stop instead
        self._consent_handled = True
        try:
            button.first.click(timeout=10_000)
            page.wait_for_url(re.compile(r"https://www\.google\.[^/]+/maps"), timeout=15_000)
        except PlaywrightError:
            return "consent_unresolved"
        return None

    @staticmethod
    def _block_signal(page: Page, hits: list[Response]) -> str | None:
        if "/sorry/" in page.url:
            return "sorry_page"
        if hits and hits[0].status in BLOCK_STATUSES:
            return f"http_{hits[0].status}"
        try:
            if page.locator('iframe[src*="recaptcha"]').count():
                return "recaptcha"
            if "unusual traffic" in page.inner_text("body", timeout=5_000).lower():
                return "unusual_traffic"
        except PlaywrightError:
            pass
        return None

    def _block(self, reason: str) -> MapsResult:
        self.blocked = True
        self.block_reason = reason
        log.warning("maps engine blocked: %s (stopping this session)", reason)
        return MapsResult(blocked=True, reason=reason)

    def _empty(self, reason: str) -> MapsResult:
        self._empty_streak += 1
        if self._empty_streak >= MAX_EMPTY_IN_A_ROW:
            return self._block(f"{MAX_EMPTY_IN_A_ROW}_empty_in_a_row:{reason}")
        return MapsResult(reason=reason)


def _route_filter(route) -> None:
    if route.request.resource_type in _BLOCKED_RESOURCES:
        route.abort()
    else:
        route.continue_()


def _place_array(d) -> list | None:
    """The place details live at d[6] of the preview response."""
    return d[6] if isinstance(d, list) and len(d) > 6 and isinstance(d[6], list) else None
