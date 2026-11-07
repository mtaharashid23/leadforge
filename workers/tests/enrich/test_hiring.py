"""Hiring signals (Phase 4 plan Task 2): JobPosting JSON-LD, careers pages, public ATS boards."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from leadforge.enrich import crawl, hiring, robots
from leadforge.enrich.extract import extract

HTML = {"content-type": "text/html; charset=utf-8"}
JOBPOSTING = json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": "Embroidery machine operator",
                         "datePosted": "2026-10-30", "validThrough": "2026-12-31", "url": "https://stitch.test/careers/operator"})


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    robots.clear_cache()
    monkeypatch.setattr(crawl, "is_public_host", lambda host: True)


def test_extract_finds_careers_links_in_many_languages_and_ats_boards():
    html = """<a href="/careers">Careers</a> <a href="/ur/naukriyan">نوکری</a> <a href="/blog">Blog</a>
              <a href="https://boards.greenhouse.io/stitchco">Open roles</a> <a href="https://jobs.lever.co/stitch">Jobs</a>
              <a href="https://jobs.ashbyhq.com/stitch-ai/123">x</a> <a href="https://apply.workable.com/stitch/">y</a>"""
    ex = extract(html, "https://stitch.test/", "PK")
    assert ex.careers_links == ["https://stitch.test/careers", "https://stitch.test/ur/naukriyan"]
    assert ex.ats_boards == {("greenhouse", "stitchco"), ("lever", "stitch"), ("ashby", "stitch-ai"), ("workable", "stitch")}
    assert "https://stitch.test/careers" not in ex.contact_links


def test_jobposting_becomes_a_dated_signal_and_expired_posts_are_ignored():
    expired = json.dumps({"@type": "JobPosting", "title": "Old role", "datePosted": "2025-01-01", "validThrough": "2025-02-01"})
    ex = extract(f'<script type="application/ld+json">{JOBPOSTING}</script><script type="application/ld+json">{expired}</script>',
                 "https://stitch.test/careers", "PK")
    found = hiring.from_extracted(ex, careers=None, now=datetime(2026, 11, 7, tzinfo=timezone.utc))
    assert [s["summary"] for s in found] == ["Hiring: Embroidery machine operator"]
    assert found[0]["observed_at"] == datetime(2026, 10, 30, tzinfo=timezone.utc)
    assert found[0]["source"] == "site" and found[0]["evidence_url"] == "https://stitch.test/careers/operator"


def test_careers_page_counts_only_when_it_says_it_is_hiring():
    yes = hiring.careers_signal("https://stitch.test/careers", "<h1>Join our team</h1><p>We're hiring tailors. Apply now.</p>")
    assert yes["summary"].startswith("Careers page") and yes["observed_at"] is None
    assert hiring.careers_signal("https://stitch.test/careers", "<p>There are no open positions at the moment.</p>") is None
    assert hiring.careers_signal("https://stitch.test/careers", "<p>Our history since 1990.</p>") is None


def test_public_ats_boards_give_count_and_newest_date():
    def ats(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "boards-api.greenhouse.io" and path == "/v1/boards/stitchco/jobs":
            return httpx.Response(200, json={"jobs": [
                {"title": "Digitizer", "first_published": "2026-11-01T10:00:00-04:00", "updated_at": "2026-11-02T10:00:00-04:00", "absolute_url": "https://boards.greenhouse.io/stitchco/jobs/1"},
                {"title": "Sales lead", "first_published": "2026-09-01T10:00:00-04:00", "absolute_url": "https://boards.greenhouse.io/stitchco/jobs/2"}]})
        if host == "api.lever.co" and path == "/v0/postings/stitch":
            return httpx.Response(200, json=[{"text": "Operator", "createdAt": 1793000000000, "hostedUrl": "https://jobs.lever.co/stitch/1"}])
        if host == "api.ashbyhq.com" and path == "/posting-api/job-board/stitch-ai":
            return httpx.Response(200, json={"jobs": [{"title": "Designer", "publishedAt": "2026-10-20T08:00:00Z", "jobUrl": "https://jobs.ashbyhq.com/stitch-ai/1"}]})
        if host == "apply.workable.com":
            return httpx.Response(404)
        return pytest.fail(f"unexpected {req.url}")

    t = httpx.MockTransport(ats)
    gh = hiring.fetch_board("greenhouse", "stitchco", transport=t)
    assert gh["count"] == 2 and gh["newest"] == datetime(2026, 11, 1, 14, tzinfo=timezone.utc) and gh["titles"][0] == "Digitizer"
    assert hiring.fetch_board("lever", "stitch", transport=t)["count"] == 1
    assert hiring.fetch_board("ashby", "stitch-ai", transport=t)["newest"] == datetime(2026, 10, 20, 8, tzinfo=timezone.utc)
    assert hiring.fetch_board("workable", "stitch", transport=t) is None  # gone or private: no signal, no error

    ex = extract('<a href="https://boards.greenhouse.io/stitchco">Jobs</a>', "https://stitch.test/", "US")
    [s] = hiring.from_extracted(ex, careers=None, transport=t)
    assert s["source"] == "ats:greenhouse" and s["summary"] == "Hiring: 2 open roles on Greenhouse (Digitizer, Sales lead)"
    assert s["key"] == "greenhouse:stitchco" and s["data"]["count"] == 2


def test_crawler_opens_one_careers_page_beyond_the_contact_pages():
    def site(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/robots.txt":
            return httpx.Response(404)
        if p == "/":
            return httpx.Response(200, headers=HTML, text='<a href="/contact">Contact</a><a href="/careers">Careers</a><a href="/jobs">Jobs</a>')
        if p == "/contact":
            return httpx.Response(200, headers=HTML, text="<p>info@stitch.test</p>")
        if p == "/careers":
            return httpx.Response(200, headers=HTML, text=f'<p>We are hiring!</p><script type="application/ld+json">{JOBPOSTING}</script>')
        return pytest.fail(f"unexpected {p}")

    r = crawl.crawl_site("https://stitch.test/", "PK", transport=httpx.MockTransport(site), min_interval=0, sleep=lambda s: None)
    assert r.careers is not None and r.careers[0] == "https://stitch.test/careers"
    assert "https://stitch.test/jobs" not in r.pages  # one careers page only
    kinds = {s["summary"] for s in hiring.from_crawl(r, now=datetime(2026, 11, 7, tzinfo=timezone.utc))}
    assert kinds == {"Hiring: Embroidery machine operator", "Careers page says it is hiring"}


def test_evidence_links_are_http_only_and_absolute():
    """Review finding: a JobPosting url like javascript:... was stored and rendered as a link."""
    evil = json.dumps({"@type": "JobPosting", "title": "Plumber", "datePosted": "2026-11-01", "url": "javascript:alert(document.domain)"})
    rel = json.dumps({"@type": "JobPosting", "title": "Tailor", "datePosted": "2026-11-01", "url": "/jobs/tailor"})
    ex = extract(f'<script type="application/ld+json">{evil}</script><script type="application/ld+json">{rel}</script>',
                 "https://stitch.test/careers", "PK")
    by = {s["data"]["title"]: s for s in hiring.from_extracted(ex, careers=None, now=datetime(2026, 11, 7, tzinfo=timezone.utc))}
    assert by["Plumber"]["evidence_url"] == "https://stitch.test/careers"  # falls back to the page it was found on
    assert by["Tailor"]["evidence_url"] == "https://stitch.test/jobs/tailor"


def test_odd_ats_answers_never_raise_and_evidence_is_the_public_board():
    def ats(req):
        if req.url.host == "boards-api.greenhouse.io":
            return httpx.Response(200, json={"jobs": None})
        if req.url.host == "api.ashbyhq.com":
            return httpx.Response(200, json=[])
        if req.url.host == "apply.workable.com":
            return httpx.Response(200, json={"jobs": [{"title": "Cutter", "updated_at": "2026-11-05"}, "junk"]})
        return httpx.Response(200, json={"jobs": [{"title": "X", "updated_at": "2026-11-05T00:00:00Z"}]})

    t = httpx.MockTransport(ats)
    assert hiring.fetch_board("greenhouse", "a", transport=t) is None
    assert hiring.fetch_board("ashby", "a", transport=t) is None
    wk = hiring.fetch_board("workable", "stitch", transport=t)
    assert wk["count"] == 1 and wk["newest"] is None  # only "published" dates count, not "updated"
    assert wk["board_url"] == "https://apply.workable.com/stitch/"


def test_careers_phrases_that_are_not_hiring():
    for text in ("<p>No job too small! Apply now for a free quote.</p>", "<p>Check vacancy for rooms this weekend.</p>",
                 "<p>مطلوب: free delivery</p>"):
        assert hiring.careers_signal("https://x.test/careers", text) is None, text


def test_crawler_tries_at_most_two_careers_links():
    tried = []

    def site(req):
        p = req.url.path
        if p == "/robots.txt":
            return httpx.Response(404)
        if p == "/":
            return httpx.Response(200, headers=HTML, text="".join(f'<a href="/vacancies/{i}">Vacancies {i}</a>' for i in range(30)))
        tried.append(p)
        return httpx.Response(404)

    crawl.crawl_site("https://stitch.test/", "PK", transport=httpx.MockTransport(site), min_interval=0, sleep=lambda s: None)
    assert len(tried) <= 2
