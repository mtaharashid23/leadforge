"""Watching pipeline leads for website changes (Phase 4 plan Task 5)."""

from __future__ import annotations

import json

from leadforge import signals
from leadforge.common.models import SourceRecord
from leadforge.enrich.crawl import CrawlResult, HomePage
from leadforge.enrich.extract import extract
from leadforge.jobs import enrich_site as es
from leadforge.resolve.merge import upsert_business
from leadforge.runner import watch
from leadforge.runner.main import run_once

PARAMS = {"keywords": ["embroidery shop"], "lat": 31.56, "lng": 74.31, "radius_km": 2, "country": "PK", "sources": ["osm"]}


def _setup(conn, ws, monkeypatch, site):
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, progress, created_at, updated_at) VALUES (%s,'leads','done',%s,'{\"message\": \"12 businesses\"}',now(),now()) RETURNING id",
                       (ws, json.dumps(PARAMS))).fetchone()["id"]
    bid, _ = upsert_business(conn, ws, sid, SourceRecord(source="osm", source_id="node/1", name="Stitch House", categories=["Embroidery shop"],
                             lat=31.56, lng=74.31, website="https://stitch.test/", extra={}), "PK")

    def fake_crawl(url, region):
        r = CrawlResult(status=site["status"], final_url="https://stitch.test/", pages=["https://stitch.test/"])
        if site["status"] == "ok":
            r.home = HomePage(html=site["html"], headers={}, cookies=set(), ttfb_ms=100, page_bytes=len(site["html"]))
            r.extracted = extract(site["html"], "https://stitch.test/", region)
        return r

    monkeypatch.setattr(es, "crawl_site", fake_crawl)
    monkeypatch.setattr(es.audit, "tls_info", lambda host: None)
    return sid, bid


def _crawl(conn, ws, sid, bid, *, watch_job=False):
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'enrich.site',%s,now(),now())",
                 (ws, None if watch_job else sid, json.dumps({"search_id": sid, "business_id": bid, "watch": watch_job})))
    run_once(conn, "w1")


WP = '<html><head><title>Stitch House | Embroidery</title><meta name="generator" content="WordPress 6.4"></head><body>info@stitch.test</body></html>'
SHOP = '<html><head><title>Stitch House | Custom patches and uniforms</title><script src="https://cdn.shopify.com/s/x.js"></script></head><body>info@stitch.test orders@stitch.test</body></html>'


def test_second_crawl_reports_what_changed_as_a_dated_signal(conn, workspace_id, monkeypatch):
    site = {"status": "ok", "html": WP}
    sid, bid = _setup(conn, workspace_id, monkeypatch, site)
    _crawl(conn, workspace_id, sid, bid)
    assert signals.for_business(conn, bid) == [] and conn.execute("SELECT site_fingerprint FROM businesses WHERE id=%s", (bid,)).fetchone()["site_fingerprint"]["ok"]

    site["html"] = SHOP
    _crawl(conn, workspace_id, sid, bid)
    [g] = signals.for_business(conn, bid)
    assert g["kind"] == "site_changed" and g["observed_at"] is not None
    assert "Website rebuilt: WordPress → Shopify" in g["data"]["changes"] and "New contact published: orders@stitch.test" in g["data"]["changes"]


def test_a_blocked_or_robots_refused_crawl_is_not_offline(conn, workspace_id, monkeypatch):
    site = {"status": "ok", "html": WP}
    sid, bid = _setup(conn, workspace_id, monkeypatch, site)
    _crawl(conn, workspace_id, sid, bid)
    for status in ("blocked", "robots_disallowed", "blocked"):
        site["status"] = status
        _crawl(conn, workspace_id, sid, bid)
    assert signals.for_business(conn, bid) == []
    assert conn.execute("SELECT site_fingerprint->>'fails' AS f FROM businesses WHERE id=%s", (bid,)).fetchone()["f"] == "0"


def test_only_pipeline_leads_are_queued_weekly_and_the_job_leaves_the_search_alone(conn, workspace_id, monkeypatch):
    site = {"status": "ok", "html": WP}
    sid, bid = _setup(conn, workspace_id, monkeypatch, site)
    other, _ = upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id="node/2", name="Not In Pipeline", categories=["Embroidery shop"],
                               lat=31.57, lng=74.31, website="https://other.test/", extra={}), "PK")
    assert watch.queue_due(conn) == 0  # nothing in the pipeline yet
    conn.execute("UPDATE businesses SET status='contacted' WHERE id=%s", (bid,))
    assert watch.queue_due(conn) == 1 and watch.queue_due(conn) == 0  # once per week
    job = conn.execute("SELECT search_id, payload FROM worker_jobs WHERE type='enrich.site'").fetchone()
    assert job["search_id"] is None and job["payload"]["watch"] is True and job["payload"]["business_id"] == bid

    run_once(conn, "w1")
    b = conn.execute("SELECT watch_checked_at, enrich_status FROM businesses WHERE id=%s", (bid,)).fetchone()
    s = conn.execute("SELECT status, progress->>'message' AS m FROM searches WHERE id=%s", (sid,)).fetchone()
    assert b["watch_checked_at"] is not None and b["enrich_status"] == "done"
    assert s["status"] == "done" and s["m"] == "12 businesses"  # the finished search is not reopened
    verify = conn.execute("SELECT search_id FROM worker_jobs WHERE type='enrich.verify'").fetchall()
    assert all(v["search_id"] is None for v in verify)
    assert other  # never queued
