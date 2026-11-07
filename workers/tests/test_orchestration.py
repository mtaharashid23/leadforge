import json

import pytest

from leadforge.common.models import SourceRecord
from leadforge.connectors.maps import grid
from leadforge.connectors.maps.engine import MapsResult
from leadforge.enrich.crawl import CrawlResult
from leadforge.enrich.extract import Extracted
from leadforge.jobs import enrich_site, enrich_verify, maps_cell, osm_area
from leadforge.runner.main import run_once
from fakes import FakeResolver

PARAMS = {"keywords": ["dentist", "dental clinic"], "lat": 24.86, "lng": 67.01, "radius_km": 1.5,
          "country": "PK", "sources": ["maps", "osm"]}


@pytest.fixture
def leads_search(conn, workspace_id):
    sid = conn.execute(
        "INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s, 'leads', %s, now(), now()) RETURNING id",
        (workspace_id, json.dumps(PARAMS)),
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s, %s, 'search.orchestrate', %s, now(), now())",
        (workspace_id, sid, json.dumps({"search_id": sid})),
    )
    return sid


def finish_post_stages(conn, sid):
    """After the last discovery/enrich job the search runs dedupe, then coverage, before it is done."""
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (sid,)).fetchone()["status"] == "running"
    for stage in ("ai.fit", "resolve.fuzzy", "coverage.compute", "coverage.boost"):
        assert [j["type"] for j in jobs(conn, sid) if j["status"] == "queued"] == [stage]
        run_once(conn, "w1")


def jobs(conn, sid, jtype=None):
    q = "SELECT * FROM worker_jobs WHERE search_id=%s" + (" AND type=%s" if jtype else "") + " ORDER BY id"
    return conn.execute(q, (sid, jtype) if jtype else (sid,)).fetchall()


def rec(i, lat=24.86, lng=67.01, website=None, phone="+92 21 3587 12{:02d}"):
    return SourceRecord(source="google_maps", source_id=f"0x1:0x{i:x}", name=f"Dental Care {i}", categories=["Dentist"],
                        lat=lat, lng=lng, phone_raw=phone.format(i) if phone else None, website=website, rating=4.5,
                        extra={"place_id": f"ChIJ{i:024d}"})


class FakeEngine:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def search(self, query, cell):
        self.calls.append((query, cell))
        return self.result


def test_orchestrate_creates_cells_and_osm_job(conn, leads_search):
    assert run_once(conn, "w1") is True

    expected = len(grid.initial_cells(24.86, 67.01, 1.5)) * 2
    assert len(jobs(conn, leads_search, "maps.cell")) == expected
    assert conn.execute("SELECT count(*) AS n FROM grid_cells WHERE search_id=%s", (leads_search,)).fetchone()["n"] == expected
    assert len(jobs(conn, leads_search, "osm.area")) == 1
    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (leads_search,)).fetchone()
    assert s["status"] == "running" and s["progress"]["stage"] == "discovering"


def test_orchestrate_is_idempotent_on_retry(conn, leads_search):
    run_once(conn, "w1")
    n = len(jobs(conn, leads_search))
    conn.execute("UPDATE worker_jobs SET status='queued', run_after=now() WHERE type='search.orchestrate'")
    run_once(conn, "w2")
    assert len(jobs(conn, leads_search)) == n


def test_maps_cell_upserts_inside_circle_splits_when_capped_and_queues_enrich(conn, leads_search, monkeypatch):
    run_once(conn, "w1")  # orchestrate
    # keep only the Maps job whose cell is nearest the search centre (records sit at the centre)
    keep = conn.execute("""SELECT j.id FROM worker_jobs j JOIN grid_cells c ON c.id = (j.payload->>'cell_id')::bigint
                           WHERE j.search_id=%s AND j.type='maps.cell'
                           ORDER BY (c.lat-24.86)^2 + (c.lng-67.01)^2, j.id LIMIT 1""", (leads_search,)).fetchone()["id"]
    conn.execute("DELETE FROM worker_jobs WHERE search_id=%s AND type <> 'search.orchestrate' AND id <> %s", (leads_search, keep))
    c = conn.execute("SELECT c.lat, c.lng FROM worker_jobs j JOIN grid_cells c ON c.id = (j.payload->>'cell_id')::bigint WHERE j.id=%s", (keep,)).fetchone()
    records = [rec(i, lat=c["lat"], lng=c["lng"], website="https://care%d.pk" % i if i < 3 else None) for i in range(19)] + [rec(99, lat=25.5)]  # one far outside
    fake = FakeEngine(MapsResult(records=records, capped=True, blocked=False, reason=None))
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: fake)

    assert run_once(conn, "w1") is True

    assert conn.execute("SELECT count(*) AS n FROM businesses").fetchone()["n"] == 19
    assert len(jobs(conn, leads_search, "enrich.site")) == 3
    parent = conn.execute("SELECT * FROM grid_cells WHERE search_id=%s AND parent_id IS NULL AND status='split'", (leads_search,)).fetchall()
    assert len(parent) == 1
    children = conn.execute("SELECT count(*) AS n FROM grid_cells WHERE parent_id=%s", (parent[0]["id"],)).fetchone()["n"]
    assert children == 4
    assert fake.calls[0][1].zoom >= 14


def test_capped_cell_with_results_outside_does_not_split(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE type IN ('maps.cell','osm.area') AND id <> (SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")
    cell = conn.execute("SELECT * FROM grid_cells ORDER BY id LIMIT 1").fetchone()
    conn.execute("UPDATE grid_cells SET depth = 1 WHERE id = %s", (cell["id"],))
    job = conn.execute("SELECT id, payload FROM worker_jobs WHERE type='maps.cell' AND status='queued'").fetchone()
    conn.execute("UPDATE worker_jobs SET payload = %s WHERE id = %s", (json.dumps({**job["payload"], "depth": 1}), job["id"]))
    far = [rec(i, lat=cell["lat"] + 0.05, lng=cell["lng"] + 0.05) for i in range(20)]  # ~7 km away
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult(far, True, False, None)))

    run_once(conn, "w1")

    assert conn.execute("SELECT status FROM grid_cells WHERE id=%s", (cell["id"],)).fetchone()["status"] == "done"
    assert conn.execute("SELECT count(*) AS n FROM grid_cells WHERE parent_id=%s", (cell["id"],)).fetchone()["n"] == 0


def test_capped_top_level_cell_zooms_in_once_when_some_results_are_inside(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE type IN ('maps.cell','osm.area') AND id <> (SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")
    cell = conn.execute("SELECT * FROM grid_cells ORDER BY id LIMIT 1").fetchone()
    mixed = [rec(100 + i, lat=cell["lat"], lng=cell["lng"]) for i in range(2)] +             [rec(i, lat=cell["lat"] + 0.05, lng=cell["lng"] + 0.05) for i in range(18)]  # banks: few inside, most city-wide
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult(mixed, True, False, None)))

    run_once(conn, "w1")

    assert conn.execute("SELECT status FROM grid_cells WHERE id=%s", (cell["id"],)).fetchone()["status"] == "split"
    assert conn.execute("SELECT count(*) AS n FROM grid_cells WHERE parent_id=%s", (cell["id"],)).fetchone()["n"] >= 1


def test_capped_top_level_cell_with_nothing_inside_does_not_split(conn, leads_search, monkeypatch):
    """Live (search #13, rural Kansas): Google filled every viewport with 20 far-away places, 0 inside;
    zooming in multiplied 96 page loads into 245 that could only find the same nothing."""
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE type IN ('maps.cell','osm.area') AND id <> (SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")
    cell = conn.execute("SELECT * FROM grid_cells ORDER BY id LIMIT 1").fetchone()
    far = [rec(i, lat=cell["lat"] + 0.05, lng=cell["lng"] + 0.05) for i in range(20)]
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult(far, True, False, None)))

    run_once(conn, "w1")

    assert conn.execute("SELECT status FROM grid_cells WHERE id=%s", (cell["id"],)).fetchone()["status"] == "done"
    assert conn.execute("SELECT count(*) AS n FROM grid_cells WHERE parent_id=%s", (cell["id"],)).fetchone()["n"] == 0


def test_maps_block_defers_cell_pauses_all_maps_jobs_and_drops_session(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    fake = FakeEngine(MapsResult(records=[], capped=False, blocked=True, reason="captcha"))
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: fake)
    dropped = []
    monkeypatch.setattr(maps_cell, "drop_engines", lambda: dropped.append(True))
    first = conn.execute("SELECT min(id) AS id FROM worker_jobs WHERE search_id=%s AND type='maps.cell'", (leads_search,)).fetchone()["id"]
    conn.execute("UPDATE worker_jobs SET priority=1 WHERE id=%s", (first,))

    run_once(conn, "w1")

    assert dropped == [True]
    assert conn.execute("SELECT count(*) AS n FROM grid_cells WHERE status='blocked'").fetchone()["n"] == 1
    job = conn.execute("SELECT status, run_after > now() + interval '10 minutes' AS later FROM worker_jobs WHERE id=%s", (first,)).fetchone()
    assert job == {"status": "queued", "later": True}  # same cell runs again after the backoff
    paused = conn.execute("SELECT count(*) AS n FROM worker_jobs WHERE type='maps.cell' AND status='queued' AND run_after > now() + interval '10 minutes'").fetchone()["n"]
    assert paused == len(jobs(conn, leads_search, "maps.cell"))
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "running"


def test_lead_found_first_by_osm_is_enriched_when_maps_adds_website(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE type='maps.cell' AND id <> (SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")
    conn.execute("UPDATE worker_jobs SET priority=1 WHERE type='osm.area'")  # this case: OSM answers before Google
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q, **kw: {"elements": [
        {"type": "node", "id": 9, "lat": 24.8601, "lon": 67.0101, "tags": {"name": "Dental Care 1", "phone": "+92 21 3587 1201"}}]})
    run_once(conn, "w1")  # osm first, no website
    assert len(jobs(conn, leads_search, "enrich.site")) == 0
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult([rec(1, website="https://care1.pk")], False, False, None)))

    run_once(conn, "w1")  # maps merges on phone and brings the website

    assert conn.execute("SELECT count(*) AS n FROM businesses").fetchone()["n"] == 1
    assert len(jobs(conn, leads_search, "enrich.site")) == 1


def test_suppressed_records_are_not_imported(conn, leads_search, monkeypatch):
    import hashlib
    run_once(conn, "w1")
    ws = conn.execute("SELECT workspace_id FROM searches WHERE id=%s", (leads_search,)).fetchone()["workspace_id"]
    conn.execute("INSERT INTO suppression_entries (workspace_id, kind, value_hash) VALUES (%s, 'phone', %s)",
                 (ws, hashlib.sha256(b"+922135871201").hexdigest()))
    conn.execute("UPDATE worker_jobs SET status='done' WHERE type='maps.cell' AND id <> (SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult([rec(1), rec(2)], False, False, None)))
    conn.execute("UPDATE worker_jobs SET priority=1 WHERE id=(SELECT min(id) FROM worker_jobs WHERE type='maps.cell')")

    run_once(conn, "w1")

    names = [r["name"] for r in conn.execute("SELECT name FROM businesses ORDER BY name")]
    assert names == ["Dental Care 2"]


def test_reaped_last_job_still_finishes_search(conn, leads_search):
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE search_id=%s AND type <> 'osm.area'", (leads_search,))
    conn.execute("UPDATE worker_jobs SET status='running', attempts=max_attempts, locked_by='gone', locked_until=now() - interval '1 second' WHERE type='osm.area'")

    run_once(conn, "w1")  # the reaper kills the job; as the last one it queues the dedupe stage, which runs right away

    assert conn.execute("SELECT status FROM worker_jobs WHERE type='osm.area'").fetchone()["status"] == "dead"
    assert conn.execute("SELECT status FROM worker_jobs WHERE type='ai.fit'").fetchone()["status"] == "done"
    run_once(conn, "w1")  # resolve.fuzzy
    run_once(conn, "w1")  # coverage.compute
    run_once(conn, "w1")  # coverage.boost (nothing weak + capped -> done)
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_osm_area_upserts(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type='maps.cell'")
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q, **kw: {"elements": [
        {"type": "node", "id": 7, "lat": 24.861, "lon": 67.011, "tags": {"name": "OSM Dental", "amenity": "dentist", "phone": "021 35870000"}},
    ]})

    run_once(conn, "w1")

    row = conn.execute("SELECT name, osm_id, phone_e164 FROM businesses").fetchone()
    assert row == {"name": "OSM Dental", "osm_id": "node/7", "phone_e164": "+922135870000"}


def test_enrich_site_stores_contacts_and_rescores(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type IN ('maps.cell','osm.area')")
    fake = FakeEngine(MapsResult(records=[rec(1, website="https://care1.pk")], capped=False, blocked=False, reason=None))
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: fake)
    ws = conn.execute("SELECT workspace_id FROM searches WHERE id=%s", (leads_search,)).fetchone()["workspace_id"]
    conn.execute("INSERT INTO grid_cells (search_id, query, lat, lng, zoom, size_m, depth, status, created_at, updated_at) VALUES (%s,'dentist',24.86,67.01,15,2000,0,'queued',now(),now())", (leads_search,))
    cell = conn.execute("SELECT max(id) AS id FROM grid_cells").fetchone()["id"]
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'maps.cell',%s,now(),now())",
                 (ws, leads_search, json.dumps({"search_id": leads_search, "cell_id": cell, "query": "dentist", "lat": 24.86, "lng": 67.01, "zoom": 15, "size_m": 2000, "depth": 0})))
    run_once(conn, "w1")  # maps.cell -> enrich job
    ex = Extracted(emails={"hello@care1.pk"}, phones=set(), whatsapp={"+923001234567"}, socials={"facebook": "https://facebook.com/care1"}, jsonld=[], contact_links=[])
    monkeypatch.setattr(enrich_site, "crawl_site", lambda url, region: CrawlResult(pages=[url], extracted=ex, status="ok", final_url=url))

    run_once(conn, "w1")  # enrich -> queues enrich.verify for the new email
    assert len(jobs(conn, leads_search, "enrich.verify")) == 1
    monkeypatch.setattr(enrich_verify, "get_resolver", lambda: FakeResolver({"care1.pk": [(10, "mx.care1.pk")]},
                                                                            {"mx.care1.pk": ["8.8.8.8"]}))
    run_once(conn, "w1")  # verify

    b = conn.execute("SELECT email, email_verdict, phone_verdict, enrich_status, score, score_breakdown FROM businesses").fetchone()
    assert b["email"] == "hello@care1.pk" and b["enrich_status"] == "done"
    assert b["email_verdict"] == "likely_valid" and b["phone_verdict"] == "plausible"
    assert b["score_breakdown"]["dims"]["reach"] == 4 and b["score_breakdown"]["model"] == "v3"
    c = conn.execute("SELECT verdict, confidence, verify_detail FROM business_contacts WHERE kind='email'").fetchone()
    assert c["verdict"] == "likely_valid" and c["verify_detail"]["mode"] == "dns"
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM business_contacts")}
    assert {"email", "whatsapp", "social", "phone"} <= kinds
    finish_post_stages(conn, leads_search)
    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (leads_search,)).fetchone()
    assert s["status"] == "done" and s["progress"]["stage"] == "done"
    assert s["progress"]["dedupe"] == {"pairs": 0, "auto_merged": 0, "queued": 0}


def test_maybe_finish_waits_for_pending_jobs(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult([], False, False, None)))
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q, **kw: {"elements": []})
    total = len(jobs(conn, leads_search))
    for _ in range(total - 2):
        run_once(conn, "w1")
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "running"
    run_once(conn, "w1")
    finish_post_stages(conn, leads_search)
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_dead_discovery_job_does_not_fail_leads_search(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type='maps.cell'")
    conn.execute("UPDATE worker_jobs SET max_attempts=1 WHERE type='osm.area'")

    def boom(q, **kw):
        raise RuntimeError("overpass down")

    monkeypatch.setattr(osm_area.overpass, "fetch", boom)
    run_once(conn, "w1")

    assert conn.execute("SELECT status FROM worker_jobs WHERE type='osm.area'").fetchone()["status"] == "dead"
    finish_post_stages(conn, leads_search)
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_large_radius_osm_is_split_into_tiles(conn, workspace_id):
    from leadforge.jobs.orchestrate import osm_tiles
    small = osm_tiles({"lat": 24.86, "lng": 67.01, "radius_km": 2})
    big = osm_tiles({"lat": 24.86, "lng": 67.01, "radius_km": 8})
    assert small == [{"lat": 24.86, "lng": 67.01, "radius_m": 2000}]
    assert 9 <= len(big) <= 16
    assert all(t["radius_m"] <= 2900 for t in big)


def test_osm_email_without_website_is_verified_and_bad_email_hidden(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type IN ('maps.cell','osm.area')")
    ws = conn.execute("SELECT workspace_id FROM searches WHERE id=%s", (leads_search,)).fetchone()["workspace_id"]
    osm_rec = SourceRecord(source="osm", source_id="node/9", name="Dental Care 9", categories=["dentist"], lat=24.86, lng=67.01,
                           phone_raw=None, website=None, email="info@gone-dental.pk", extra={})
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q, **kw: {"elements": []})
    monkeypatch.setattr(osm_area.overpass, "parse", lambda data: [osm_rec])
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'osm.area',%s,now(),now())",
                 (ws, leads_search, json.dumps({"search_id": leads_search, "lat": 24.86, "lng": 67.01, "radius_m": 1500})))
    run_once(conn, "w1")  # osm.area -> verify queued (no website to crawl)
    monkeypatch.setattr(enrich_verify, "get_resolver", lambda: FakeResolver({}))  # gone-dental.pk = NXDOMAIN
    run_once(conn, "w1")

    b = conn.execute("SELECT email, email_verdict FROM businesses").fetchone()
    assert b["email"] is None and b["email_verdict"] == "invalid"
    assert conn.execute("SELECT verdict FROM business_contacts WHERE kind='email'").fetchone()["verdict"] == "invalid"
    finish_post_stages(conn, leads_search)
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_site_without_email_gets_guessed_role_emails_that_never_become_the_lead_email(conn, leads_search, monkeypatch):
    from leadforge.enrich.crawl import HomePage

    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type IN ('maps.cell','osm.area')")
    ws = conn.execute("SELECT workspace_id FROM searches WHERE id=%s", (leads_search,)).fetchone()["workspace_id"]
    conn.execute("INSERT INTO grid_cells (search_id, query, lat, lng, zoom, size_m, depth, status, created_at, updated_at) VALUES (%s,'dentist',24.86,67.01,15,2000,0,'queued',now(),now())", (leads_search,))
    cell = conn.execute("SELECT max(id) AS id FROM grid_cells").fetchone()["id"]
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult([rec(2, website="https://care2.pk")], False, False, None)))
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'maps.cell',%s,now(),now())",
                 (ws, leads_search, json.dumps({"search_id": leads_search, "cell_id": cell, "query": "dentist", "lat": 24.86, "lng": 67.01, "zoom": 15, "size_m": 2000, "depth": 0})))
    run_once(conn, "w1")
    home = HomePage(html="<html><head><title>Care 2</title></head><body>&copy; 2018 Care</body></html>", headers={"server": "nginx"},
                    cookies=set(), ttfb_ms=250, page_bytes=900)
    monkeypatch.setattr(enrich_site, "crawl_site", lambda url, region: CrawlResult(pages=[url], extracted=Extracted(), status="ok",
                                                                                   final_url=url, home=home))
    monkeypatch.setattr(enrich_site.audit, "tls_info", lambda host: None)
    monkeypatch.setattr(enrich_verify, "get_resolver", lambda: FakeResolver({"care2.pk": [(10, "mx.care2.pk")]}, {"mx.care2.pk": ["8.8.8.8"]}))
    run_once(conn, "w1")  # enrich.site
    run_once(conn, "w1")  # enrich.verify

    b = conn.execute("SELECT email, email_verdict, tech, site_audit, score_breakdown FROM businesses").fetchone()
    assert b["email"] is None and b["email_verdict"] is None
    assert {t["name"] for t in b["tech"]} == {"Nginx"}
    assert {"no_viewport", "stale_copyright", "no_meta_description", "no_analytics"} <= set(b["site_audit"]["issues"])
    assert b["score_breakdown"]["dims"]["need"] == 5
    rows = conn.execute("SELECT value, origin, verdict FROM business_contacts WHERE kind='email' ORDER BY value").fetchall()
    assert [(r["value"], r["origin"], r["verdict"]) for r in rows] == [("contact@care2.pk", "guessed", "risky"), ("info@care2.pk", "guessed", "risky")]


def test_fuzzy_stage_merges_duplicates_before_search_is_done(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type IN ('maps.cell','osm.area')")
    ws = conn.execute("SELECT workspace_id FROM searches WHERE id=%s", (leads_search,)).fetchone()["workspace_id"]
    from leadforge.resolve.merge import upsert_business
    upsert_business(conn, ws, leads_search, rec(1, phone=None), "PK")  # "Dental Care 1"
    upsert_business(conn, ws, leads_search, SourceRecord(source="osm", source_id="node/7", name="Dental Care 1 Clinic",
                                                         categories=["dentist"], lat=24.86005, lng=67.01, extra={}), "PK")
    from leadforge.runner import searches
    searches.maybe_finish(conn, leads_search)  # nothing left running -> queues the dedupe stage
    finish_post_stages(conn, leads_search)

    assert conn.execute("SELECT count(*) AS n FROM businesses").fetchone()["n"] == 1
    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (leads_search,)).fetchone()
    assert s["status"] == "done" and s["progress"]["dedupe"]["auto_merged"] == 1


def test_osm_waits_behind_google_where_only_public_mirrors_answer(conn, leads_search, monkeypatch):
    """Public mirrors are slow and often down; with them first, a US search showed 0 leads for 20+ min."""
    from leadforge.jobs import orchestrate as orch
    monkeypatch.delenv("OVERPASS_URL", raising=False)
    run_once(conn, "w1")
    osm = conn.execute("SELECT priority FROM worker_jobs WHERE search_id=%s AND type='osm.area'", (leads_search,)).fetchone()["priority"]
    maps = conn.execute("SELECT max(priority) AS p FROM worker_jobs WHERE search_id=%s AND type='maps.cell'", (leads_search,)).fetchone()["p"]
    assert osm == orch.PRIORITY_OSM_PUBLIC and osm > maps


def test_osm_goes_first_when_our_own_server_covers_the_area(monkeypatch):
    from leadforge.jobs import orchestrate as orch
    monkeypatch.setenv("OVERPASS_URL", "http://overpass/api/interpreter")
    monkeypatch.setattr(orch.regions, "own_server_covers", lambda lat, lng: True)
    assert orch.osm_priority(24.86, 67.01) == orch.PRIORITY_OSM
    monkeypatch.setattr(orch.regions, "own_server_covers", lambda lat, lng: False)
    assert orch.osm_priority(39.78, -100.45) == orch.PRIORITY_OSM_PUBLIC


def test_progress_says_it_is_waiting_for_public_osm_when_only_that_is_left(conn, leads_search):
    """Live (Austin): every site was checked but the screen kept saying "Searching sources" while the
    slow public OSM servers (run last outside our regions) were still being asked."""
    from leadforge.runner import searches
    run_once(conn, "w1")
    conn.execute("UPDATE worker_jobs SET status='done' WHERE search_id=%s AND type <> 'osm.area'", (leads_search,))
    searches.refresh_progress(conn, leads_search)
    msg = conn.execute("SELECT progress->>'message' AS m FROM searches WHERE id=%s", (leads_search,)).fetchone()["m"]
    assert msg.startswith("Asking OpenStreetMap")
