"""search.orchestrate: plan a leads search into discovery jobs."""

from __future__ import annotations

import json
import os

from leadforge import profiles
from leadforge.connectors.osm import regions
from leadforge.connectors.maps import grid
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

PRIORITY_OSM = 50  # our own Overpass answers in well under a second: run it first
# Outside our loaded regions only the public mirrors answer; they are slow and often down, so OSM there
# waits until Google and the website checks are done (a dead mirror must never hold up the first leads).
PRIORITY_OSM_PUBLIC = 170
# Public Overpass servers time out on one big area query; above this radius we send ~4 km tiles.
OSM_SINGLE_QUERY_MAX_KM = 3
OSM_TILE_M = 4000
PRIORITY_MAPS = 100


def enqueue(conn, workspace_id: int, search_id: int, job_type: str, payload: dict, priority: int, key: str | None = None) -> None:
    conn.execute(
        """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, priority, idempotency_key, created_at, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, now(), now()) ON CONFLICT (idempotency_key) DO NOTHING""",
        (workspace_id, search_id, job_type, json.dumps(payload), priority, key),
    )


def enqueue_cell(conn, workspace_id: int, search_id: int, query: str, cell: grid.Cell, parent_id: int | None = None) -> int:
    cell_id = conn.execute(
        """INSERT INTO grid_cells (search_id, parent_id, query, lat, lng, zoom, size_m, depth, status, created_at, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'queued', now(), now()) RETURNING id""",
        (search_id, parent_id, query, cell.lat, cell.lng, cell.zoom, cell.size_m, cell.depth),
    ).fetchone()["id"]
    enqueue(conn, workspace_id, search_id, "maps.cell", {
        "search_id": search_id, "cell_id": cell_id, "query": query, "lat": cell.lat, "lng": cell.lng,
        "zoom": cell.zoom, "size_m": cell.size_m, "depth": cell.depth,
    }, PRIORITY_MAPS + cell.depth, key=f"maps:{search_id}:{cell_id}")
    return cell_id


def osm_tiles(p: dict) -> list[dict]:
    """Query areas for Overpass: the search circle itself, or tiles covering it for big radii.
    Each tile is queried with the circle circumscribing its square (half diagonal)."""
    if p["radius_km"] <= OSM_SINGLE_QUERY_MAX_KM:
        return [{"lat": p["lat"], "lng": p["lng"], "radius_m": int(p["radius_km"] * 1000)}]
    return [{"lat": c.lat, "lng": c.lng, "radius_m": int(c.size_m * 0.71) + 1}
            for c in grid.initial_cells(p["lat"], p["lng"], p["radius_km"], cell_m=OSM_TILE_M)]


def osm_priority(lat: float, lng: float) -> int:
    own = (os.environ.get("OVERPASS_URL") or "").strip()
    return PRIORITY_OSM if own and regions.own_server_covers(lat, lng) else PRIORITY_OSM_PUBLIC


def enqueue_osm_tiles(conn, workspace_id: int, search_id: int, p: dict) -> int:
    tiles = osm_tiles(p)
    priority = osm_priority(p["lat"], p["lng"])
    for i, tile in enumerate(tiles):
        enqueue(conn, workspace_id, search_id, "osm.area", {"search_id": search_id, **tile}, priority,
                key=f"osm:{search_id}:{i}")
    return len(tiles)


@handler("search.orchestrate")
def orchestrate(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    ctx.progress(0, 0, "Planning search areas")

    with conn.transaction():
        already = conn.execute("SELECT 1 FROM grid_cells WHERE search_id = %s LIMIT 1", (search["id"],)).fetchone()
        if "maps" in p["sources"] and not already:
            cells = grid.initial_cells(p["lat"], p["lng"], p["radius_km"])
            for keyword in profiles.maps_queries(p):
                for cell in cells:
                    enqueue_cell(conn, job.workspace_id, search["id"], keyword, cell)
        if "osm" in p["sources"]:
            enqueue_osm_tiles(conn, job.workspace_id, search["id"], p)
        if "commoncrawl" in p["sources"]:
            enqueue(conn, job.workspace_id, search["id"], "cc.area", {"search_id": search["id"]}, PRIORITY_OSM + 10,
                    key=f"cc:{search['id']}")
        if "fsq" in p["sources"]:
            enqueue(conn, job.workspace_id, search["id"], "fsq.area", {"search_id": search["id"]}, PRIORITY_OSM,
                    key=f"fsq:{search['id']}")
        ctx.heartbeat()
