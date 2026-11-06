"""fsq.area: Foursquare OS Places for the search circle, from the local country extract (spec §4.2)."""

from __future__ import annotations

from leadforge.connectors.fsq import query as fsq
from leadforge.jobs.common import after_upsert
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load


@handler("fsq.area")
def fsq_area(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    if not fsq.available(p.get("country")):
        conn.execute("""UPDATE searches SET progress = progress || jsonb_build_object('fsq_note', %s::text) WHERE id = %s""",
                     (f"Foursquare data for {p.get('country')} is not downloaded yet", job.search_id))
        return
    records = fsq.search(p["country"], p["lat"], p["lng"], p["radius_km"] * 1000, p["keywords"])
    ctx.heartbeat()
    for rec in records:
        business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
        if business_id is not None:
            after_upsert(conn, job.workspace_id, search, business_id)
