import json

import pytest

from leadforge.common.models import SourceRecord
from leadforge.connectors.maps import grid
from leadforge.connectors.maps.engine import MapsResult
from leadforge.enrich.crawl import CrawlResult
from leadforge.enrich.extract import Extracted
from leadforge.jobs import enrich_site, maps_cell, osm_area
from leadforge.runner.main import run_once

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
    far = [rec(i, lat=cell["lat"] + 0.05, lng=cell["lng"] + 0.05) for i in range(20)]  # ~7 km away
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
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q: {"elements": [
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

    assert run_once(conn, "w1") is False  # nothing to claim, but the reaper ran

    assert conn.execute("SELECT status FROM worker_jobs WHERE type='osm.area'").fetchone()["status"] == "dead"
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_osm_area_upserts(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type='maps.cell'")
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q: {"elements": [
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

    run_once(conn, "w1")  # enrich

    b = conn.execute("SELECT email, enrich_status, score, score_breakdown FROM businesses").fetchone()
    assert b["email"] == "hello@care1.pk" and b["enrich_status"] == "done"
    assert b["score_breakdown"]["reach"] == 40
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM business_contacts")}
    assert {"email", "whatsapp", "social", "phone"} <= kinds
    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (leads_search,)).fetchone()
    assert s["status"] == "done" and s["progress"]["stage"] == "done"


def test_maybe_finish_waits_for_pending_jobs(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    monkeypatch.setattr(maps_cell, "get_engine", lambda hl, gl: FakeEngine(MapsResult([], False, False, None)))
    monkeypatch.setattr(osm_area.overpass, "fetch", lambda q: {"elements": []})
    total = len(jobs(conn, leads_search))
    for _ in range(total - 2):
        run_once(conn, "w1")
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "running"
    run_once(conn, "w1")
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_dead_discovery_job_does_not_fail_leads_search(conn, leads_search, monkeypatch):
    run_once(conn, "w1")
    conn.execute("DELETE FROM worker_jobs WHERE type='maps.cell'")
    conn.execute("UPDATE worker_jobs SET max_attempts=1 WHERE type='osm.area'")

    def boom(q):
        raise RuntimeError("overpass down")

    monkeypatch.setattr(osm_area.overpass, "fetch", boom)
    run_once(conn, "w1")

    assert conn.execute("SELECT status FROM worker_jobs WHERE type='osm.area'").fetchone()["status"] == "dead"
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (leads_search,)).fetchone()["status"] == "done"


def test_large_radius_osm_is_split_into_tiles(conn, workspace_id):
    from leadforge.jobs.orchestrate import osm_tiles
    small = osm_tiles({"lat": 24.86, "lng": 67.01, "radius_km": 2})
    big = osm_tiles({"lat": 24.86, "lng": 67.01, "radius_km": 8})
    assert small == [{"lat": 24.86, "lng": 67.01, "radius_m": 2000}]
    assert 9 <= len(big) <= 16
    assert all(t["radius_m"] <= 2900 for t in big)
