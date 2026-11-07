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


def test_careers_page_counts_only_when_it_lists_a_role():
    yes = hiring.careers_signal("https://stitch.test/careers",
                                "<h1>Join our team</h1><p>We're hiring. Apply now.</p><ul><li>Senior Tailor</li><li>Machine Operator – night shift</li></ul>")
    assert yes["summary"] == "Careers page lists open roles: Senior Tailor, Machine Operator"
    assert yes["observed_at"] is None and yes["data"]["roles"] == ["Senior Tailor", "Machine Operator"]
    assert hiring.careers_signal("https://stitch.test/careers", "<h1>Join our team</h1><p>We're hiring tailors. Apply now.</p>") is None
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
    assert kinds == {"Hiring: Embroidery machine operator"}  # the page names no role in a list or heading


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


def test_culture_form_and_elsewhere_pages_are_not_hiring():
    """Gate check (2026-11-07): 10 of 16 sampled careers signals were pages like these."""
    culture = ("<h1>Careers</h1><h2>Grow with us</h2><p>Join our team and be part of the family. Explore opportunities.</p>"
               "<a href='/apply'>Apply now</a>")
    form = "<h1>Join Our Team</h1><form><label>Name</label><label>CV</label><button>Apply</button></form>"
    elsewhere = "<h1>Careers</h1><p>We are hiring! Our jobs are posted on LinkedIn.</p><ul><li>Developer</li></ul>"
    nav_only = "<nav><a href='/team'>Team Member Portal</a></nav><p>Apply for a loyalty card.</p>"
    for html in (culture, form, elsewhere, nav_only):
        assert hiring.careers_signal("https://x.test/careers", html) is None, html


def test_a_title_ends_with_the_role_and_one_role_needs_an_explicit_opening():
    """Second gate pass (2026-11-07): page copy was read as roles."""
    copy_not_roles = ["Crew-to-manager pathways", "Summer internships and placement years", "Internships and placements",
                      "Please note that our graduate and apprentice roles for 2026", "Manchester Accountants",
                      "Accountants for TV and Film", "Intern and co-op program (opens in a new tab)",
                      "Step Up Courses for those aspiring to be General Managers or", "Stylist for all departments"]
    for text in copy_not_roles:
        assert hiring._title(text) is None, text
    assert hiring._title("QA Specialist – Mobile Applications") == "QA Specialist"
    assert hiring._title("Job Advertisement: Tax Manager (Private Client and Corporate") == "Tax Manager"
    assert hiring._title("Cashier / FOH Front of House") == "Cashier"
    assert hiring._title("Barista") == "Barista"

    perks = "<h1>Careers</h1><p>Apply today.</p><h3>Perks</h3><ul><li>Fitness trainer</li><li>Free lunch</li></ul>"
    assert hiring.careers_signal("https://x.test/careers", perks) is None  # one "role", no opening stated
    one_open = "<h1>We're hiring</h1><ul><li>Senior Accountant</li></ul>"
    assert hiring.careers_signal("https://x.test/careers", one_open)["data"]["roles"] == ["Senior Accountant"]
    two = "<h1>Careers</h1><ul><li>Barista – Clifton</li><li>Kitchen Porter</li></ul><a>Apply</a>"
    assert hiring.careers_signal("https://x.test/careers", two)["data"]["roles"] == ["Barista", "Kitchen Porter"]


def test_closed_cards_closed_banners_benefits_and_fragments_are_not_openings():
    """Third gate pass (2026-11-07): Centangle, Data X, Arbisoft, CodeCrab, Alhazen."""
    cards = ("<h1>Careers</h1><p>Open positions</p>"
             "<div><h3>QA Specialist – Mobile Applications</h3><a>Apply</a></div>"
             "<div><h3>Senior Data Engineer</h3><span>No longer accepting applications</span></div>"
             "<div><h3>AI Engineer</h3><span>No longer accepting applications</span></div>")
    assert hiring.careers_signal("https://c.test/careers", cards)["data"]["roles"] == ["QA Specialist"]
    banner = "<h1>Careers</h1><p>Summer Internships Closed</p><ul><li>Frontend Web Development Intern</li><li>Backend Developer Intern</li></ul><a>Apply</a>"
    assert hiring.careers_signal("https://d.test/careers", banner) is None
    perks = ("<h1>Careers</h1><p>We are hiring. Open positions on our job board.</p>"
             "<h2>Our benefits</h2><ul><li>Fitness trainer</li><li>Health insurance</li></ul>")
    assert hiring.careers_signal("https://a.test/careers", perks) is None
    assert hiring._title("We Are Hiring Professional WordPress Developer") == "Professional WordPress Developer"
    assert hiring._title("preferably as PHP Developer") is None


def test_roles_inside_benefit_cards_are_perks():
    """Live (Arbisoft): an h4 "Fitness trainer" in a benefitItemCard, after testimonial h4s, on a page saying "open positions"."""
    page = ("<h1>Careers</h1><p>See open positions on our job board.</p>"
            "<div class='testimonial'><h4>Syeda Aliha Ali</h4></div>"
            "<div class='zvt-Ca_benefitItemCard'><h4>Fitness trainer</h4><p>Stay fit at work</p></div>")
    assert hiring.careers_signal("https://a.test/careers", page) is None
