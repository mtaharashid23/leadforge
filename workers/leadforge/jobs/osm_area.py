"""osm.area: one Overpass query for the search circle (spec §4.2)."""

from __future__ import annotations

from leadforge import profiles
from leadforge.connectors.maps import grid
from leadforge.connectors.osm import overpass, tags
from leadforge import signals
from leadforge.jobs.common import after_upsert
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load


@handler("osm.area")
def osm_area(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    keywords = profiles.all_terms(p) + ([p["preset"]] if p.get("preset") else [])
    pl = job.payload  # a tile of the search area (older jobs: the whole circle)
    query = overpass.build_query(profiles.all_terms(p), tags.tags_for(keywords), pl.get("lat", p["lat"]), pl.get("lng", p["lng"]),
                                 pl.get("radius_m", int(p["radius_km"] * 1000)))

    # Cached answers first; own server, then public mirrors. Blocked/HTTP errors raise -> retried with
    # backoff by the runner. The heartbeat between endpoints keeps the lease while mirrors are slow.
    data = overpass.fetch(query, conn=conn, on_attempt=ctx.heartbeat, lat=pl.get("lat", p["lat"]), lng=pl.get("lng", p["lng"]))
    ctx.heartbeat()

    for rec in overpass.parse(data):
        if rec.lat is None or not grid.inside(rec.lat, rec.lng, p["lat"], p["lng"], p["radius_km"]):
            continue
        if profiles.excluded(rec.name, rec.categories, p):
            continue
        business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
        if business_id is not None:
            signals.from_listing(conn, job.workspace_id, business_id, rec)  # opening/listing date, if published
            after_upsert(conn, job.workspace_id, search, business_id)
