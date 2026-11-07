from pathlib import Path

import httpx
import pytest

from leadforge.common.http import USER_AGENT
from leadforge.enrich import crawl, robots

FIX = Path(__file__).parent.parent / "fixtures" / "html"
HTML = {"content-type": "text/html; charset=utf-8"}


def load(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    robots.clear_cache()
    monkeypatch.setattr(crawl, "is_public_host", lambda host: host != "internal.test")


def run(handler, url="https://acme.test/", region="US", **kw):
    return crawl.crawl_site(
        url, region, transport=httpx.MockTransport(handler), min_interval=0, sleep=lambda s: None, **kw
    )


def site(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    if p == "/robots.txt":
        return httpx.Response(404)
    if p == "/":
        return httpx.Response(200, headers=HTML, text=load("home.html"))
    if p == "/contact-us":
        return httpx.Response(200, headers=HTML, text=load("contact.html"))
    if p == "/about":
        return httpx.Response(200, headers=HTML, text="<p>About, mail team@acme.test</p>")
    return httpx.Response(404)


def test_crawl_follows_contact_page():
    seen = []

    def h(req):
        seen.append((req.url.path, req.headers["user-agent"]))
        return site(req)

    r = run(h, url="https://acme.test/")
    assert r.status == "ok"
    assert r.pages[0] == "https://acme.test/"
    # home.html links to www.acme-dental.com absolute? no: relative links only
    assert "https://acme.test/contact-us" in r.pages and "https://acme.test/about" in r.pages
    assert "blog" not in " ".join(r.pages)
    assert {"info@acme-dental.com", "team@acme.test"} <= r.extracted.emails
    assert all(ua == USER_AGENT for _, ua in seen)


def test_crawl_respects_robots():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return site(req)

    r = run(h)
    assert r.status == "robots_disallowed" and r.pages == []


def test_crawl_robots_blocks_only_some_pages():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /contact-us\n")
        return site(req)

    r = run(h)
    assert r.status == "ok"
    assert "https://acme.test/contact-us" not in r.pages


def test_crawl_rejects_private_redirect():
    hits = []

    def h(req):
        hits.append(req.url.host)
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://internal.test/admin"})

    r = run(h)
    assert r.status == "unreachable"
    assert "internal.test" not in hits


def test_crawl_private_start_host_never_requested():
    hits = []
    r = run(lambda req: hits.append(req) or httpx.Response(200), url="http://internal.test/")
    assert r.status == "unreachable" and hits == []


def test_crawl_unreachable_status():
    def h(req):
        raise httpx.ConnectTimeout("boom")

    r = run(h)
    assert r.status == "unreachable" and r.pages == [] and r.final_url is None


def test_crawl_blocked_on_429_and_403():
    for code in (403, 429):
        robots.clear_cache()
        r = run(lambda req, c=code: httpx.Response(404) if req.url.path == "/robots.txt" else httpx.Response(c))
        assert r.status == "blocked"


def test_crawl_not_html():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    assert run(h).status == "not_html"


def test_crawl_caps_pages_and_body_size():
    links = "".join(f'<a href="/contact{i}">contact {i}</a>' for i in range(10))
    big = "<p>x</p>" * 400_000  # > 2 MB

    def h(req):
        p = req.url.path
        if p == "/robots.txt":
            return httpx.Response(404)
        if p == "/":
            return httpx.Response(200, headers=HTML, text=links + big + "late@acme.test")
        return httpx.Response(200, headers=HTML, text="<p>hi</p>")

    r = run(h)
    assert len(r.pages) <= 4
    assert "late@acme.test" not in r.extracted.emails  # truncated at 2 MB


def test_crawl_follows_redirect_and_reports_final_url():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.host == "acme.test":
            return httpx.Response(301, headers={"location": "https://www.acme.test/"})
        return httpx.Response(200, headers=HTML, text="<p>mail me@acme.test</p>")

    r = run(h)
    assert r.status == "ok" and r.final_url == "https://www.acme.test/"
    assert "me@acme.test" in r.extracted.emails


def test_politeness_sleep_between_requests_to_same_host():
    sleeps = []
    t = [100.0]
    crawl.crawl_site(
        "https://acme.test/", "US", transport=httpx.MockTransport(site),
        min_interval=1.0, sleep=lambda s: (sleeps.append(s), t.__setitem__(0, t[0] + s)),
        monotonic=lambda: t[0],
    )
    assert sleeps and all(0 < s <= 1.0 for s in sleeps)


def test_a_malformed_link_skips_that_page_instead_of_failing_the_job():
    """Live (Austin): httpx raised InvalidURL for one odd contact link; the exception was not caught,
    the job died after 5 attempts and the lead was never enriched."""
    def h(req):
        p = req.url.path
        if p == "/robots.txt":
            return httpx.Response(404)
        if p == "/":
            return httpx.Response(200, headers=HTML, text='<a href="/contact">Contact</a><a href="/about">About</a><p>hi@acme.test</p>')
        if p == "/contact":
            raise httpx.InvalidURL("For absolute URLs, path must be empty or begin with '/'")
        return httpx.Response(200, headers=HTML, text="<p>team@acme.test</p>")

    r = run(h)
    assert r.status == "ok" and "https://acme.test/about" in r.pages
    assert {"hi@acme.test", "team@acme.test"} <= r.extracted.emails
