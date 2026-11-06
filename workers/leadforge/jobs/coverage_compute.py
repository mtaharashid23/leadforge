"""coverage.compute: per-cell coverage indicator for a finished search (spec §4.3, §23.2)."""

from __future__ import annotations

import json
import math

from leadforge.connectors.maps import grid
from leadforge.coverage.estimate import estimate_cell, summarise
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

DISCOVERY_SOURCES = ("google_maps", "osm", "fsq")
M_PER_DEG_LAT = 111_320


def assign(cells: list[grid.Cell], lat: float, lng: float) -> int | None:
    """Index of the cell whose square contains the point (nearest centre when on an edge)."""
    best, best_d = None, math.inf
    m_lng = M_PER_DEG_LAT * math.cos(math.radians(lat))
    for i, c in enumerate(cells):
        dy, dx = (lat - c.lat) * M_PER_DEG_LAT, (lng - c.lng) * m_lng
        if abs(dy) <= c.size_m / 2 + 1 and abs(dx) <= c.size_m / 2 + 1:
            d = dy * dy + dx * dx
            if d < best_d:
                best, best_d = i, d
    return best


@handler("coverage.compute")
def coverage_compute(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    cells = grid.initial_cells(p["lat"], p["lng"], p["radius_km"])
    members: list[list[set[str]]] = [[] for _ in cells]
    rows = conn.execute(
        """SELECT b.id, b.lat, b.lng,
                  COALESCE(array_agg(DISTINCT sr.source) FILTER (WHERE sr.source IS NOT NULL), '{}') AS sources
             FROM search_business sb
             JOIN businesses b ON b.id = sb.business_id
             LEFT JOIN business_sources bs ON bs.business_id = b.id
             LEFT JOIN source_records sr ON sr.id = bs.source_record_id
            WHERE sb.search_id = %s AND b.lat IS NOT NULL AND b.status <> 'suppressed'
            GROUP BY b.id""",
        (job.search_id,),
    ).fetchall()
    for r in rows:
        i = assign(cells, r["lat"], r["lng"])
        if i is not None:
            members[i].append({s for s in r["sources"] if s in DISCOVERY_SOURCES})

    estimates = [estimate_cell(m) for m in members]
    with conn.transaction():
        conn.execute("DELETE FROM coverage_cells WHERE search_id = %s", (job.search_id,))
        for c, e in zip(cells, estimates):
            conn.execute(
                """INSERT INTO coverage_cells (workspace_id, search_id, lat, lng, size_m, found, by_source, pair_overlap, estimate,
                       coverage, band, basis, computed_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())""",
                (job.workspace_id, job.search_id, c.lat, c.lng, c.size_m, e.found, json.dumps(e.by_source), json.dumps(e.overlaps),
                 e.estimate, e.coverage, e.band, e.basis),
            )
        summary = summarise(estimates)
        summary["sources_requested"] = p.get("sources", [])
        conn.execute("UPDATE searches SET progress = progress || jsonb_build_object('coverage', %s::jsonb), updated_at = now() WHERE id = %s",
                     (json.dumps(summary), job.search_id))
