"""Coverage indicator (Phase 2 plan Task 6)."""

from __future__ import annotations

import json

from leadforge.common.models import SourceRecord
from leadforge.coverage.estimate import chapman, estimate_cell, summarise
from leadforge.jobs import coverage_compute
from leadforge.resolve.merge import upsert_business
from leadforge.runner.main import run_once

G, O, F = "google_maps", "osm", "fsq"


def test_chapman_matches_hand_calculation():
    assert round(chapman(40, 30, 20), 2) == round(41 * 31 / 21 - 1, 2)


def test_high_overlap_is_high_band():
    # 40 seen by Maps, 30 by OSM, 27 by both → nearly everything already seen
    cell = [{G, O}] * 27 + [{G}] * 13 + [{O}] * 3
    e = estimate_cell(cell)
    assert e.found == 43 and e.by_source == {G: 40, O: 30} and e.overlaps == {f"{G}|{O}": 27}
    assert e.estimate >= 43 and e.band == "high" and e.basis == f"{G}|{O}"


def test_low_overlap_is_low_band():
    cell = [{G, O}] * 3 + [{G}] * 30 + [{O}] * 25
    e = estimate_cell(cell)
    assert e.band == "low" and e.coverage < 0.5 and e.estimate > e.found


def test_single_source_or_tiny_overlap_is_insufficient_never_a_number():
    only_maps = estimate_cell([{G}] * 50)
    assert only_maps.band == "insufficient" and only_maps.estimate is None and only_maps.basis == "only google_maps"
    tiny = estimate_cell([{G, O}] * 2 + [{G}] * 10 + [{O}] * 10)
    assert tiny.band == "insufficient" and tiny.coverage is None
    assert estimate_cell([]).band == "empty"


def test_best_overlapping_pair_is_used_with_three_sources():
    cell = [{G, O, F}] * 10 + [{G, F}] * 10 + [{G}] * 5 + [{O}] * 2
    e = estimate_cell(cell)
    assert e.basis == f"{F}|{G}" and e.overlaps[f"{F}|{G}"] == 20


def test_summary_counts_bands_and_measured_share():
    s = summarise([estimate_cell([{G, O}] * 27 + [{G}] * 13 + [{O}] * 3), estimate_cell([{G}] * 5), estimate_cell([])])
    assert s["bands"] == {"high": 1, "medium": 0, "low": 0, "insufficient": 1, "empty": 1}
    assert s["found"] == 48 and s["measured_found"] == 43 and s["band"] == "high"


def test_coverage_job_runs_after_dedupe_and_stores_cells(conn, workspace_id):
    params = {"keywords": ["salon"], "lat": 33.6938, "lng": 73.0652, "radius_km": 1, "country": "PK", "sources": ["maps", "osm"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    for i in range(4):  # each found by both sources (exact phone match merges them)
        phone = f"+92 51 2870{i:03d}"
        upsert_business(conn, workspace_id, sid, SourceRecord(source="google_maps", source_id=f"0x9:0x{i}", name=f"Glam Studio {i}",
                        categories=["Beauty salon"], lat=33.6938 + i * 0.0006, lng=73.0652, phone_raw=phone, extra={}), "PK")
        upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id=f"node/{i}", name=f"Glam Studio {i}",
                        categories=["hairdresser"], lat=33.6938 + i * 0.0006, lng=73.0652, phone_raw=phone, extra={}), "PK")
    upsert_business(conn, workspace_id, sid, SourceRecord(source="google_maps", source_id="0x9:0xff", name="Hair Lounge",
                    categories=["Beauty salon"], lat=33.6941, lng=73.0655, extra={}), "PK")
    from leadforge.runner import searches
    searches.maybe_finish(conn, sid)
    run_once(conn, "w1")  # ai.fit (no-op without AI) -> queues resolve.fuzzy
    run_once(conn, "w1")  # resolve.fuzzy -> queues coverage.compute
    assert conn.execute("SELECT status FROM worker_jobs WHERE search_id=%s AND type='coverage.compute'", (sid,)).fetchone()["status"] == "queued"
    run_once(conn, "w1")  # coverage.compute -> queues coverage.boost
    run_once(conn, "w1")  # coverage.boost: nothing capped -> search done

    cells = conn.execute("SELECT * FROM coverage_cells WHERE search_id=%s ORDER BY found DESC", (sid,)).fetchall()
    assert sum(c["found"] for c in cells) == 5
    top = cells[0]
    assert top["by_source"] == {G: 5, O: 4} and top["pair_overlap"] == {f"{G}|{O}": 4} and top["band"] == "high"
    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (sid,)).fetchone()
    assert s["status"] == "done" and s["progress"]["coverage"]["found"] == 5 and s["progress"]["coverage"]["sources_requested"] == ["maps", "osm"]


def test_assign_point_to_cell():
    from leadforge.connectors.maps import grid
    cells = grid.initial_cells(24.86, 67.01, 2)
    i = coverage_compute.assign(cells, 24.86, 67.01)
    assert i is not None and abs(cells[i].lat - 24.86) < 0.02
    assert coverage_compute.assign(cells, 25.5, 67.01) is None
