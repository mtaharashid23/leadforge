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
    assert got == {("site", "Hiring: Digitizer"), ("site", "Careers page says it is hiring")}
    b = conn.execute("SELECT score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert b["score_breakdown"]["dims"]["timing"] == 5 and "Digitizer" in b["score_breakdown"]["reasons"]["timing"]
