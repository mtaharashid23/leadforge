"""Buying signals and the Timing dimension (Phase 4 plan Task 1, spec §10)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from leadforge import signals
from leadforge.common.models import SourceRecord
from leadforge.resolve.merge import upsert_business
from leadforge.runner import searches
from leadforge.scoring.score import score

NOW = datetime(2026, 11, 7, tzinfo=timezone.utc)
BIZ = {"name": "Stitch House", "categories": ["Embroidery shop"], "website": "https://stitch.pk", "enrich_note": None,
       "site_audit": {"issues": []}, "rating": 4.6, "review_count": None}


def sig(kind="hiring", days=None, summary="Hiring: machine operator"):
    return {"kind": kind, "source": "site", "summary": summary, "evidence_url": "https://stitch.pk/careers",
            "observed_at": None if days is None else NOW - timedelta(days=days)}


def test_recent_signal_scores_timing_with_age_decay():
    for days, want in [(3, 5), (14, 5), (30, 4), (45, 4), (90, 3), (120, 3)]:
        r = score(BIZ, [], ["embroidery shop"], signals=[sig(days=days)], now=NOW)
        assert r.parts["timing"] == want, days
        assert "timing" in r.measured and "Hiring: machine operator" in r.reasons["timing"]


def test_best_recent_signal_wins():
    r = score(BIZ, [], ["embroidery shop"], signals=[sig(days=100), sig("new_listing", days=10, summary="Listed 10 days ago")], now=NOW)
    assert r.parts["timing"] == 5 and r.reasons["timing"].startswith("Listed 10 days ago")


def test_old_or_undated_signals_never_pull_a_lead_down():
    """A weak Timing value would rank a lead below one with no signal at all (renormalisation), so only
    signals from the last 120 days score; older and undated ones are kept as evidence."""
    base = score(BIZ, [], ["embroidery shop"], now=NOW)
    for s in (sig(days=400), sig(days=None)):
        r = score(BIZ, [], ["embroidery shop"], signals=[s], now=NOW)
        assert r.parts["timing"] is None and r.total == base.total
        assert "not recent" in r.reasons["timing"] or "undated" in r.reasons["timing"]
    assert base.parts["timing"] is None and base.reasons["timing"] == "no buying signal found yet"


def test_non_timing_kinds_do_not_score_timing():
    r = score(BIZ, [], ["embroidery shop"], signals=[sig("reviews", days=2, summary="12 reviews on site")], now=NOW)
    assert r.parts["timing"] is None


def _business(conn, workspace_id):
    params = {"keywords": ["embroidery shop"], "lat": 31.56, "lng": 74.31, "radius_km": 2, "country": "PK", "sources": ["osm"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','done',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    bid, _ = upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id="node/7", name="Stitch House",
                             categories=["Embroidery shop"], lat=31.56, lng=74.31, extra={}), "PK")
    return bid, params


def test_record_upserts_one_row_per_evidence_and_rescore_uses_it(conn, workspace_id):
    bid, params = _business(conn, workspace_id)
    searches.rescore(conn, bid, params)
    before = conn.execute("SELECT score, score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert before["score_breakdown"]["dims"]["timing"] is None

    recent = datetime.now(timezone.utc) - timedelta(days=5)
    for _ in range(2):  # same evidence twice -> one row
        signals.record(conn, workspace_id, bid, "hiring", "site", key="https://stitch.pk/careers#operator",
                       summary="Hiring: machine operator", observed_at=recent, evidence_url="https://stitch.pk/careers",
                       data={"title": "Machine operator"})
    assert conn.execute("SELECT count(*) AS n FROM business_signals WHERE business_id=%s", (bid,)).fetchone()["n"] == 1

    searches.rescore(conn, bid, params)
    after = conn.execute("SELECT score, score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert after["score_breakdown"]["dims"]["timing"] == 5 and after["score"] > before["score"]
    assert signals.for_business(conn, bid)[0]["summary"] == "Hiring: machine operator"


def test_enrich_site_records_hiring_signals_and_rescores(conn, workspace_id, monkeypatch):
    from leadforge.enrich.crawl import CrawlResult, HomePage
    from leadforge.enrich.extract import extract
    from leadforge.jobs import enrich_site as es
    from leadforge.runner.main import run_once

    bid, params = _business(conn, workspace_id)
    conn.execute("UPDATE businesses SET website='https://stitch.test/', domain='stitch.test' WHERE id=%s", (bid,))
    sid = conn.execute("SELECT search_id FROM search_business WHERE business_id=%s", (bid,)).fetchone()["search_id"]
    posted = (datetime.now(timezone.utc) - timedelta(days=6)).date().isoformat()
    careers_html = ('<p>We are hiring!</p><script type="application/ld+json">'
                    + json.dumps({"@type": "JobPosting", "title": "Digitizer", "datePosted": posted, "url": "https://stitch.test/careers/1"}) + "</script>")

    def fake_crawl(url, region):
        r = CrawlResult(status="ok", final_url="https://stitch.test/", pages=["https://stitch.test/", "https://stitch.test/careers"])
        r.home = HomePage(html="<html><body>Stitch</body></html>", headers={}, cookies=set(), ttfb_ms=100, page_bytes=40)
        r.extracted = extract(careers_html, "https://stitch.test/careers", region)
        r.careers = ("https://stitch.test/careers", careers_html)
        return r

    monkeypatch.setattr(es, "crawl_site", fake_crawl)
    monkeypatch.setattr(es.audit, "tls_info", lambda host: None)
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'enrich.site',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid, "business_id": bid})))
    run_once(conn, "w1")

    got = {(s["source"], s["summary"]) for s in signals.for_business(conn, bid)}
    assert got == {("site", "Hiring: Digitizer")}  # the careers page itself names no role in a list or heading
    b = conn.execute("SELECT score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert b["score_breakdown"]["dims"]["timing"] == 5 and "Digitizer" in b["score_breakdown"]["reasons"]["timing"]


def test_a_signal_never_lowers_a_score():
    """Review finding: a 30- or 100-day signal (Timing 4 or 3) averaged a lead with high other
    dimensions down below the same lead with no signal."""
    top = {**BIZ, "website": None, "enrich_note": "no website", "rating": 4.9, "review_count": 200}
    contacts = [{"kind": "email", "verdict": "valid", "value": "a@b.pk"}]
    base = score(top, contacts, ["embroidery shop"], now=NOW)
    for days in (30, 100):
        r = score(top, contacts, ["embroidery shop"], signals=[sig(days=days)], now=NOW)
        assert r.total >= base.total, days
    assert score(BIZ, [], ["embroidery"], signals=[sig(days=3)], now=NOW).total >= score(BIZ, [], ["embroidery"], now=NOW).total


def test_expired_job_posts_stop_counting():
    expired = {**sig(days=5), "data": {"valid_through": (NOW - timedelta(days=1)).isoformat()}}
    assert score(BIZ, [], ["embroidery shop"], signals=[expired], now=NOW).parts["timing"] is None


def test_same_evidence_keeps_its_first_date(conn, workspace_id):
    """Sites that print today's date as datePosted on every page view must not look new forever."""
    bid, _ = _business(conn, workspace_id)
    first = datetime(2026, 9, 1, tzinfo=timezone.utc)
    for when in (first, datetime(2026, 11, 6, tzinfo=timezone.utc)):
        signals.record(conn, workspace_id, bid, "hiring", "site", key="jobposting:x", summary="Hiring: x", observed_at=when)
    assert signals.for_business(conn, bid)[0]["observed_at"] == first


def test_recrawl_removes_hiring_signals_that_are_gone(conn, workspace_id):
    bid, _ = _business(conn, workspace_id)
    for key in ("jobposting:a", "jobposting:b"):
        signals.record(conn, workspace_id, bid, "hiring", "site", key=key, summary=key, observed_at=NOW)
    signals.record(conn, workspace_id, bid, "new_listing", "fsq", key="fsq:1", summary="Listed", observed_at=NOW)
    signals.replace_hiring(conn, workspace_id, bid, [{"source": "site", "key": "jobposting:b", "summary": "b", "observed_at": NOW,
                                                     "evidence_url": None, "data": {}}])
    assert {(s["kind"], s["summary"]) for s in signals.for_business(conn, bid)} == {("hiring", "b"), ("new_listing", "Listed")}


def test_enrich_site_survives_a_broken_hiring_check(conn, workspace_id, monkeypatch):
    from leadforge.enrich.crawl import CrawlResult, HomePage
    from leadforge.jobs import enrich_site as es
    from leadforge.runner.main import run_once

    bid, _ = _business(conn, workspace_id)
    conn.execute("UPDATE businesses SET website='https://stitch.test/', domain='stitch.test' WHERE id=%s", (bid,))
    sid = conn.execute("SELECT search_id FROM search_business WHERE business_id=%s", (bid,)).fetchone()["search_id"]

    def fake_crawl(url, region):
        r = CrawlResult(status="ok", final_url="https://stitch.test/", pages=["https://stitch.test/"])
        r.home = HomePage(html="<html><body>hi@stitch.test</body></html>", headers={}, cookies=set(), ttfb_ms=100, page_bytes=40)
        r.extracted.emails = {"hi@stitch.test"}
        return r

    monkeypatch.setattr(es, "crawl_site", fake_crawl)
    monkeypatch.setattr(es.audit, "tls_info", lambda host: None)
    monkeypatch.setattr(es.hiring, "from_crawl", lambda r: 1 / 0)
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'enrich.site',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid, "business_id": bid})))
    run_once(conn, "w1")
    row = conn.execute("SELECT enrich_status, email FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert row["enrich_status"] == "done" and row["email"] == "hi@stitch.test"


def test_decay_job_rescores_leads_whose_signals_are_ageing(conn, workspace_id):
    from leadforge.runner.main import run_once
    bid, params = _business(conn, workspace_id)
    signals.record(conn, workspace_id, bid, "hiring", "site", key="k", summary="Hiring: x",
                   observed_at=datetime.now(timezone.utc) - timedelta(days=3))
    searches.rescore(conn, bid, params)
    assert conn.execute("SELECT score_breakdown->'dims'->>'timing' AS t FROM businesses WHERE id=%s", (bid,)).fetchone()["t"] == "5"
    conn.execute("UPDATE business_signals SET observed_at = now() - interval '60 days 6 hours' WHERE business_id=%s", (bid,))
    assert signals.queue_decay(conn) == 1 and signals.queue_decay(conn) == 0  # once a day
    run_once(conn, "w1")
    b = conn.execute("SELECT score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()["score_breakdown"]
    assert b["dims"]["timing"] != 5 and "60 days ago" in b["reasons"]["timing"]  # stepped down (3, or not scored if 3 would lower it)


def test_enrich_site_records_site_reviews_and_size_uses_them(conn, workspace_id, monkeypatch):
    from leadforge.enrich.crawl import CrawlResult, HomePage
    from leadforge.enrich.extract import extract
    from leadforge.jobs import enrich_site as es
    from leadforge.runner.main import run_once

    bid, _ = _business(conn, workspace_id)
    conn.execute("UPDATE businesses SET website='https://stitch.test/', domain='stitch.test', rating=4.4 WHERE id=%s", (bid,))
    sid = conn.execute("SELECT search_id FROM search_business WHERE business_id=%s", (bid,)).fetchone()["search_id"]
    home = '<script type="application/ld+json">' + json.dumps({"@type": "LocalBusiness", "aggregateRating": {"ratingValue": 4.8, "reviewCount": 64}}) + "</script>"
    pages = {"html": home}

    def fake_crawl(url, region):
        r = CrawlResult(status="ok", final_url="https://stitch.test/", pages=["https://stitch.test/"])
        r.home = HomePage(html=pages["html"], headers={}, cookies=set(), ttfb_ms=100, page_bytes=40)
        r.extracted = extract(pages["html"], "https://stitch.test/", region)
        return r

    monkeypatch.setattr(es, "crawl_site", fake_crawl)
    monkeypatch.setattr(es.audit, "tls_info", lambda host: None)

    def run_enrich():
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'enrich.site',%s,now(),now())",
                     (workspace_id, sid, json.dumps({"search_id": sid, "business_id": bid})))
        run_once(conn, "w1")

    run_enrich()
    [g] = signals.for_business(conn, bid)
    assert g["kind"] == "reviews" and g["summary"] == "4.8★ from 64 reviews on its website"
    size = conn.execute("SELECT score_breakdown->'dims'->>'size' AS s, score_breakdown->'reasons'->>'size' AS r FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert size["s"] == "4" and "published on its website" in size["r"]

    pages["html"] = "<p>new site, no reviews widget</p>"
    run_enrich()
    assert signals.for_business(conn, bid) == []  # gone from the site: gone from the lead


def test_a_new_domain_is_evidence_and_does_not_score():
    """Phase 4 gate: new_domain precision 83 % (< 90 %), so it is shown but never moves Timing."""
    domain = {**sig(days=10), "kind": "new_domain", "summary": "Website domain stitch.pk registered October 2026"}
    r = score(BIZ, [], ["embroidery shop"], signals=[domain], now=NOW)
    assert "timing" not in r.measured and r.total == score(BIZ, [], ["embroidery shop"], signals=[], now=NOW).total
