"""maps.place: Full-mode details for one lead the user picked (spec §5.1 step 4, Phase 2 plan Task 9).

One polite page load of the place itself. Fills fields the listing lacked (phone, website, categories,
opening hours). Review counts are never taken: Google hides them from logged-out visitors."""

from __future__ import annotations

import json
import logging

from leadforge.jobs.common import after_upsert
from leadforge.jobs.maps_cell import BLOCK_BACKOFF_MINUTES, drop_engines, get_engine
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Deferred, Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

log = logging.getLogger("leadforge.maps_place")


@handler("maps.place")
def maps_place(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    biz = conn.execute("SELECT id, google_place_id, status FROM businesses WHERE id = %s AND workspace_id = %s",
                       (job.payload["business_id"], job.workspace_id)).fetchone()
    if biz is None or biz["status"] == "suppressed" or not biz["google_place_id"]:
        return

    result = get_engine("en", p["country"].lower()).place(biz["google_place_id"])
    ctx.heartbeat()
    if result.blocked:
        drop_engines()  # never evade: fresh session after the backoff, all queued Google work paused
        conn.execute(
            """UPDATE worker_jobs SET run_after = GREATEST(run_after, now() + make_interval(mins => %s)), updated_at = now()
                WHERE type IN ('maps.cell', 'maps.place') AND status = 'queued'""",
            (BLOCK_BACKOFF_MINUTES,),
        )
        raise Deferred(BLOCK_BACKOFF_MINUTES * 60, f"google_block:{result.reason}")

    hours = None
    for rec in result.records:
        business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
        if business_id is None:
            continue
        hours = rec.extra.get("hours")
        after_upsert(conn, job.workspace_id, search, business_id)
    conn.execute(
        """UPDATE businesses SET full_details_at = now(), hours = COALESCE(%s::jsonb, hours), updated_at = now() WHERE id = %s""",
        (json.dumps(hours) if hours else None, biz["id"]),
    )
    log.info("full details for business %s: %s", biz["id"], result.reason or "ok")
