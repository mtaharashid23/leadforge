"""Throwaway helper: capture ONE real `/search?tbm=map` response as a gzipped test fixture.

Usage (inside the worker container):
    python scripts/capture_maps_fixture.py "dentist" 24.86 67.01 14 en pk tests/fixtures/maps/search_dentist_karachi.json.gz

Polite by design: one page load, honest default Chromium UA, images/fonts/media blocked,
consent answered with "Reject all", and it STOPS (exit 2) on any block signal — no retries.
"""

from __future__ import annotations

import gzip
import sys
import time
from urllib.parse import quote

from playwright.sync_api import sync_playwright

BLOCKED_TYPES = {"image", "font", "media"}


def main() -> int:
    query, lat, lng, zoom, hl, gl, out = sys.argv[1:8]
    url = f"https://www.google.com/maps/search/{quote(query)}/@{lat},{lng},{zoom}z?hl={hl}&gl={gl}"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(locale=f"{hl}-{gl.upper()}", viewport={"width": 1280, "height": 720})
        ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in BLOCKED_TYPES else r.continue_())
        page = ctx.new_page()
        hits = []
        page.on("response", lambda r: hits.append(r) if "/search?tbm=map" in r.url else None)
        resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        print("doc status", resp.status if resp else None, "url", page.url)
        if "consent.google" in page.url:
            print("consent page -> Reject all")
            page.get_by_role("button", name="Reject all").first.click()
            page.wait_for_load_state("domcontentloaded")
        if "/sorry/" in page.url or (resp and resp.status in (403, 429, 503)):
            print("BLOCK SIGNAL: stopping")
            return 2
        deadline = time.monotonic() + 12
        while not hits and time.monotonic() < deadline:
            page.wait_for_timeout(250)
        if page.locator('iframe[src*="recaptcha"]').count() or "unusual traffic" in page.inner_text("body").lower():
            print("BLOCK SIGNAL (captcha/unusual traffic): stopping")
            return 2
        if not hits:
            print("no /search?tbm=map response within 12 s")
            return 1
        r = hits[0]
        body = r.text()
        print("search status", r.status, "bytes", len(body), "UA", page.evaluate("navigator.userAgent"))
        with gzip.open(out, "wt", encoding="utf-8") as fh:
            fh.write(body)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
