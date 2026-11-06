"""coverage.boost: search harder where coverage is weak (spec §4.3: "cell jahan coverage < threshold →
zoom-in"). Runs once per search, after the first coverage report.

A coverage cell qualifies when its band is low or insufficient and some Google Maps cell inside it came
back capped (20 results) without being split. Those Maps cells are split one level deeper. At most
MAX_EXTRA_NAVS new page loads, highest-yield cells first, so Google traffic stays polite.
"""

from __future__ import annotations

import json
import math

from leadforge.connectors.maps import grid
from leadforge.jobs.orchestrate import enqueue_cell
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

MAX_EXTRA_NAVS = 16
CAP = 20
M_PER_DEG_LAT = 111_320


@handler("coverage.boost")
def coverage_boost(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    weak = conn.execute(
        """SELECT * FROM coverage_cells WHERE search_id = %s AND band IN ('low', 'insufficient') AND found > 0
            ORDER BY found DESC""", (job.search_id,)).fetchall()
    queued, cells_boosted = 0, 0
    with conn.transaction():
        for c in weak:
            half_lat = c["size_m"] / 2 / M_PER_DEG_LAT
            half_lng = c["size_m"] / 2 / (M_PER_DEG_LAT * math.cos(math.radians(c["lat"])))
            capped = conn.execute(
                """SELECT * FROM grid_cells g
                    WHERE g.search_id = %s AND g.status = 'done' AND COALESCE(g.result_count, 0) >= %s
                      AND g.lat BETWEEN %s AND %s AND g.lng BETWEEN %s AND %s
                      AND NOT EXISTS (SELECT 1 FROM grid_cells ch WHERE ch.parent_id = g.id)
                    ORDER BY g.depth, g.id""",
                (job.search_id, CAP, c["lat"] - half_lat, c["lat"] + half_lat, c["lng"] - half_lng, c["lng"] + half_lng),
            ).fetchall()
            boosted_here = False
            for g in capped:
                cell = grid.Cell(lat=g["lat"], lng=g["lng"], zoom=g["zoom"], size_m=g["size_m"], depth=g["depth"])
                children = [ch for ch in grid.split(cell)
                            if grid.haversine_km(ch.lat, ch.lng, p["lat"], p["lng"]) <= p["radius_km"] + ch.size_m / 1000]
                if not children or queued + len(children) > MAX_EXTRA_NAVS:
                    continue
                for ch in children:
                    enqueue_cell(conn, job.workspace_id, job.search_id, g["query"], ch, parent_id=g["id"])
                conn.execute("UPDATE grid_cells SET status = 'split', note = 'coverage boost', updated_at = now() WHERE id = %s", (g["id"],))
                queued += len(children)
                boosted_here = True
            cells_boosted += boosted_here
            if queued >= MAX_EXTRA_NAVS:
                break
        conn.execute(
            """UPDATE searches SET progress = progress || jsonb_build_object('boost', %s::jsonb, 'boost_round', %s::int),
                      updated_at = now() WHERE id = %s""",
            (json.dumps({"weak_cells": len(weak), "cells_boosted": cells_boosted, "queued": queued}), 1 if queued else 0, job.search_id),
        )
