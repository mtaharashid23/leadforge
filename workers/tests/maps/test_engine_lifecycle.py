"""Live (gate searches, 2026-11-07): after a Pakistan search, every Maps cell of the next UAE and UK searches
died with "Playwright Sync API inside the asyncio loop": each locale's engine started its own sync
Playwright in the same thread. One Playwright + browser per process, one context per locale."""

from __future__ import annotations

from leadforge.jobs import maps_cell


def test_engines_for_two_countries_run_in_one_worker_thread():
    try:
        pk = maps_cell.get_engine("en", "pk")
        ae = maps_cell.get_engine("en", "ae")  # used to raise: second sync_playwright() in the same thread
        assert pk is not ae
        assert pk._ctx is not None and ae._ctx is not None and pk._ctx is not ae._ctx
        page = ae._ctx.new_page()  # the context really works
        page.set_content("<p>ok</p>")
        assert page.inner_text("p") == "ok"
        page.close()
    finally:
        maps_cell.drop_engines()
    # and a fresh start after everything was closed works too
    try:
        assert maps_cell.get_engine("en", "gb")._ctx is not None
    finally:
        maps_cell.drop_engines()
