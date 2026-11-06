"""Coverage boost (Phase 3 plan Task 9)."""

from __future__ import annotations

import json

from leadforge.runner import searches
from leadforge.runner.main import run_once

PARAMS = {"keywords": ["bank"], "lat": 24.849, "lng": 67.0068, "radius_km": 2, "country": "PK", "sources": ["maps"]}


def test_weak_cell_with_capped_maps_cell_is_zoomed_once_then_restaged(conn, workspace_id):
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(PARAMS))).fetchone()["id"]
    capped = conn.execute("""INSERT INTO grid_cells (search_id, query, lat, lng, zoom, size_m, depth, status, result_count, created_at, updated_at)
                             VALUES (%s, 'bank', 24.849, 67.0068, 15, 2000, 0, 'done', 20, now(), now()) RETURNING id""", (sid,)).fetchone()["id"]
    conn.execute("""INSERT INTO grid_cells (search_id, query, lat, lng, zoom, size_m, depth, status, result_count, created_at, updated_at)
                    VALUES (%s, 'bank', 24.86, 67.02, 15, 2000, 0, 'done', 6, now(), now())""", (sid,))  # not capped: left alone
    conn.execute("""INSERT INTO coverage_cells (workspace_id, search_id, lat, lng, size_m, found, by_source, pair_overlap, band)
                    VALUES (%s, %s, 24.849, 67.0068, 2000, 30, '{"google_maps": 24, "osm": 10}', '{"google_maps|osm": 4}', 'low')""",
                 (workspace_id, sid))
    for stage in ("ai.fit", "resolve.fuzzy", "coverage.compute"):
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, status, created_at, updated_at) VALUES (%s,%s,%s,%s,'done',now(),now())",
                     (workspace_id, sid, stage, json.dumps({"search_id": sid, "round": 0})))

    searches.maybe_finish(conn, sid)  # -> queues coverage.boost (round 0)
    run_once(conn, "w1")

    children = conn.execute("SELECT count(*) AS n FROM grid_cells WHERE parent_id = %s", (capped,)).fetchone()["n"]
    s = conn.execute("SELECT status, progress FROM searches WHERE id = %s", (sid,)).fetchone()
    assert children == 4 and s["status"] == "running"
    assert s["progress"]["boost"] == {"weak_cells": 1, "cells_boosted": 1, "queued": 4} and s["progress"]["boost_round"] == 1
    assert conn.execute("SELECT count(*) AS n FROM worker_jobs WHERE search_id = %s AND type = 'maps.cell' AND status = 'queued'", (sid,)).fetchone()["n"] == 4

    # the extra Maps cells finish; round 1 re-runs the stages (no second boost) and the search completes
    conn.execute("UPDATE worker_jobs SET status = 'done' WHERE search_id = %s AND type = 'maps.cell'", (sid,))
    searches.maybe_finish(conn, sid)
    for _ in range(3):
        run_once(conn, "w1")
    types = [r["type"] for r in conn.execute("SELECT type FROM worker_jobs WHERE search_id = %s AND payload->>'round' = '1' ORDER BY id", (sid,))]
    assert types == ["ai.fit", "resolve.fuzzy", "coverage.compute"]
    assert conn.execute("SELECT status FROM searches WHERE id = %s", (sid,)).fetchone()["status"] == "done"
