"""Common Crawl discovery (Phase 4 plan Task 6): country TLD index → candidate domains → own crawl decides
whether the business is in the searched area."""

from __future__ import annotations

import json

import duckdb
import pytest

from leadforge.connectors.cc import index, verify
from leadforge.enrich.crawl import CrawlResult, HomePage
from leadforge.enrich.extract import extract

ROWS = [  # url_surtkey, url, host, registered domain, path, status
    ("pk,stitchhouse)/", "https://stitchhouse.pk/", "stitchhouse.pk", "stitchhouse.pk", "/", 200),
    ("pk,stitchhouse)/contact", "https://stitchhouse.pk/contact", "stitchhouse.pk", "stitchhouse.pk", "/contact", 200),
    ("pk,com,bigshop)/embroidered-dress-1", "https://bigshop.com.pk/embroidered-dress-1", "bigshop.com.pk", "bigshop.com.pk", "/embroidered-dress-1", 200),
    ("pk,com,bigshop)/embroidered-dress-2", "https://bigshop.com.pk/embroidered-dress-2", "bigshop.com.pk", "bigshop.com.pk", "/embroidered-dress-2", 200),
    ("pk,com,bigshop)/embroidered-dress-3", "https://bigshop.com.pk/embroidered-dress-3", "bigshop.com.pk", "bigshop.com.pk", "/embroidered-dress-3", 200),
    ("pk,lahoreembroidery)/", "https://lahoreembroidery.pk/", "lahoreembroidery.pk", "lahoreembroidery.pk", "/", 200),
    ("pk,dead-embroidery)/", "https://dead-embroidery.pk/", "dead-embroidery.pk", "dead-embroidery.pk", "/", 404),
    ("pk,bakery)/", "https://bakery.pk/", "bakery.pk", "bakery.pk", "/", 200),
    ("ae,embroidery)/", "https://embroidery.ae/", "embroidery.ae", "embroidery.ae", "/", 200),
]


@pytest.fixture
def cc_file(tmp_path):
    path = tmp_path / "part-0.parquet"
    con = duckdb.connect()
    con.execute("CREATE TABLE t (url_surtkey VARCHAR, url VARCHAR, url_host_name VARCHAR, url_host_registered_domain VARCHAR, url_path VARCHAR, fetch_status SMALLINT)")
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?)", ROWS)
    con.execute(f"COPY (SELECT * FROM t ORDER BY url_surtkey) TO '{path.as_posix()}' (FORMAT PARQUET)")
    con.close()
    return path


def test_country_prefix_and_no_us():
    assert index.tld_prefix("PK") == "pk," and index.tld_prefix("GB") == "uk," and index.tld_prefix("au") == "au,"
    assert index.tld_prefix("US") is None  # .com is ~45% of the index: not searchable by country


def test_candidates_rank_domain_name_matches_first_and_skip_dead_pages(cc_file):
    found = index.candidates([str(cc_file)], "pk,", ["embroidery shop"], limit=10)
    assert [c["domain"] for c in found] == ["lahoreembroidery.pk", "bigshop.com.pk"]
    assert found[0]["host_match"] and not found[1]["host_match"] and found[1]["pages"] == 3


def test_plan_picks_only_files_whose_range_holds_the_country_and_estimates_bytes():
    ranges = [{"url": "a", "groups": [{"lo": "com,a)/", "hi": "com,z)/", "bytes": 100}]},
              {"url": "b", "groups": [{"lo": "nz,a)/", "hi": "pk,c)/", "bytes": 40}, {"lo": "pk,d)/", "hi": "pl,a)/", "bytes": 60}]},
              {"url": "c", "groups": [{"lo": "pl,b)/", "hi": "ru,a)/", "bytes": 500}]}]
    files, est = index.plan(ranges, "pk,")
    assert files == ["b"] and est == 100


def _crawl(html, url="https://lahoreembroidery.pk/"):
    r = CrawlResult(status="ok", final_url=url, pages=[url])
    r.home = HomePage(html=html, headers={}, cookies=set(), ttfb_ms=50, page_bytes=len(html))
    r.extracted = extract(html, url, "PK")
    return r


PARAMS = {"keywords": ["embroidery shop"], "lat": 31.5656, "lng": 74.3141, "radius_km": 3, "country": "PK", "place_label": "Anarkali, Lahore"}


def test_in_area_by_map_location_address_or_phone_area_code():
    geo = '<script type="application/ld+json">' + json.dumps({"@type": "LocalBusiness", "name": "Lahore Embroidery House",
                                                               "geo": {"latitude": 31.566, "longitude": 74.315}}) + "</script>"
    v = verify.in_area(_crawl(geo), PARAMS)
    assert v["name"] == "Lahore Embroidery House" and v["lat"] == 31.566 and "map location" in v["reason"]

    phone = "<title>Stitch House | Embroidery</title><p>Call 042 35761234</p>"
    v = verify.in_area(_crawl(phone), PARAMS)
    assert v["name"] == "Stitch House" and v["lat"] is None and "Lahore" in v["reason"]

    far_geo = geo.replace("31.566", "24.86").replace("74.315", "67.01")
    karachi_phone = "<title>Karachi Stitch</title><p>021 35871201</p>"
    nothing = "<title>Embroidery</title><p>We ship everywhere</p>"
    for html in (far_geo, karachi_phone, nothing):
        assert verify.in_area(_crawl(html), PARAMS) is None


def test_the_country_name_never_counts_as_the_place():
    """Live (Karachi furniture via Common Crawl): with "Clifton, Karachi, Pakistan" as the place, every
    Pakistani mobile number (geocoded only to "Pakistan") and every address ending in "Pakistan" matched,
    so Lahore shops were added to a Karachi search."""
    karachi = {**PARAMS, "lat": 24.82, "lng": 67.03, "place_label": "Clifton, Karachi, Pakistan"}
    lahore_mobile = "<title>Barry's Furniture</title><p>0301 8450526</p>"
    lahore_address = ('<script type="application/ld+json">' + json.dumps({"@type": "FurnitureStore", "name": "KN Fabrication",
                      "address": {"streetAddress": "Plot 5, Bagrian Road", "addressLocality": "Lahore", "addressCountry": "Pakistan"}}) + "</script>")
    for html in (lahore_mobile, lahore_address):
        assert verify.in_area(_crawl(html, "https://barrys.pk/"), karachi) is None
    karachi_landline = "<title>Bombay Furniture</title><p>021 34541324</p>"
    assert verify.in_area(_crawl(karachi_landline, "https://bombay.pk/"), karachi)["reason"] == "phone area code: Karachi"


def test_generic_titles_are_not_names():
    karachi = {**PARAMS, "lat": 24.82, "lng": 67.03, "place_label": "Clifton, Karachi, Pakistan"}
    og = '<meta property="og:site_name" content="City Furniture"><title>Home</title><p>021 34541324</p>'
    assert verify.in_area(_crawl(og, "https://cityfurniture.pk/"), karachi)["name"] == "City Furniture"
    second = "<title>Home | Galaxy Furniture</title><p>021 34541324</p>"
    assert verify.in_area(_crawl(second, "https://galaxyfurniture.pk/"), karachi)["name"] == "Galaxy Furniture"
    bare = "<title>Welcome</title><p>021 34541324</p>"
    assert verify.in_area(_crawl(bare, "https://www.bilalfurniture.pk/"), karachi)["name"] == "bilalfurniture.pk"


def test_cc_site_job_adds_only_businesses_in_the_area(conn, workspace_id, monkeypatch):
    from leadforge.jobs import cc_jobs
    from leadforge.runner.main import run_once

    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps({**PARAMS, "sources": ["commoncrawl"]}))).fetchone()["id"]
    sites = {"inlahore.pk": "<title>Stitch House | Embroidery</title><p>042 35761234 info@inlahore.pk</p>",
             "inkarachi.pk": "<title>Karachi Stitch</title><p>021 35871201</p>"}
    monkeypatch.setattr(cc_jobs, "crawl_site", lambda url, region: _crawl(sites[url.split("//")[1].strip("/")], url))
    for d in sites:
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'cc.site',%s,now(),now())",
                     (workspace_id, sid, json.dumps({"search_id": sid, "domain": d})))
        run_once(conn, "w1")

    rows = conn.execute("SELECT name, website, domain, lat FROM businesses").fetchall()
    assert [(r["name"], r["domain"], r["lat"]) for r in rows] == [("Stitch House", "inlahore.pk", None)]
    src = conn.execute("SELECT source, source_id FROM source_records").fetchall()
    assert [(s["source"], s["source_id"]) for s in src] == [("commoncrawl", "inlahore.pk")]


def test_a_domain_known_from_another_search_is_checked_again_for_this_one(conn, workspace_id, monkeypatch):
    from leadforge.jobs import cc_jobs
    from leadforge.runner.main import run_once

    mk = lambda: conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",  # noqa: E731
                              (workspace_id, json.dumps({**PARAMS, "sources": ["commoncrawl"]}))).fetchone()["id"]
    html = "<title>Stitch House | Embroidery</title><p>042 35761234</p>"
    crawls = []
    monkeypatch.setattr(cc_jobs, "crawl_site", lambda url, region: crawls.append(url) or _crawl(html, url))
    first, second = mk(), mk()
    for sid in (first, first, second):
        conn.execute("DELETE FROM worker_jobs WHERE type <> 'cc.site' AND status = 'queued'")  # only cc.site runs here (no real crawl)
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'cc.site',%s,now(),now())",
                     (workspace_id, sid, json.dumps({"search_id": sid, "domain": "inlahore.pk"})))
        run_once(conn, "w1")
    assert len(crawls) == 2  # the repeat in the first search was skipped, the second search checked it again
    linked = {r["search_id"] for r in conn.execute("SELECT search_id FROM search_business")}
    assert linked == {first, second}
