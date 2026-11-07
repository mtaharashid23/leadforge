"""maps.cell: one Google Maps search for one keyword in one grid cell (spec §5)."""

from __future__ import annotations

import atexit
import logging

from leadforge import profiles
from leadforge.connectors.maps import grid
from leadforge.connectors.maps import engine as engine_mod
from leadforge.connectors.maps.engine import MapsEngine
from leadforge.jobs.common import after_upsert
from leadforge.jobs.orchestrate import enqueue_cell
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Deferred, Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

log = logging.getLogger(__name__)

BLOCK_BACKOFF_MINUTES = 15
# Google returns up to 20 results even for a tiny viewport, often from well outside it. A cell is
# only saturated (worth splitting) when the cap is hit AND enough results sit inside the cell.
SPLIT_MIN_INSIDE = 8

_engines: dict[tuple[str, str], MapsEngine] = {}


def get_engine(hl: str, gl: str) -> MapsEngine:
    """One browser context per locale, all in the worker's one shared browser, reused across jobs."""
    key = (hl, gl)
    if key not in _engines:
        engine = MapsEngine(hl=hl, gl=gl)
        engine.start()
        _engines[key] = engine
    return _engines[key]


def drop_engines() -> None:
    """Close every browser session and the shared browser; the next job starts a fresh one."""
    for engine in list(_engines.values()):
        try:
            engine.close()
        except Exception:  # noqa: BLE001
            pass
    _engines.clear()
    try:
        engine_mod.shutdown()
    except Exception:  # noqa: BLE001
        pass


atexit.register(drop_engines)


@handler("maps.cell")
def maps_cell(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    pl = job.payload
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    cell = grid.Cell(lat=pl["lat"], lng=pl["lng"], zoom=pl["zoom"], size_m=pl["size_m"], depth=pl["depth"])

    result = get_engine("en", p["country"].lower()).search(pl["query"], cell)
    ctx.heartbeat()

    if result.blocked:
        # Never evade. Google limits per IP, so: drop the session, pause ALL queued Maps work on this
        # worker's queue for the backoff, and run this cell again afterwards with a fresh session.
        drop_engines()
        conn.execute("UPDATE grid_cells SET status='blocked', note=%s, updated_at=now() WHERE id=%s", (result.reason, pl["cell_id"]))
        conn.execute(
            """UPDATE worker_jobs SET run_after = GREATEST(run_after, now() + make_interval(mins => %s)), updated_at = now()
                WHERE type = 'maps.cell' AND status = 'queued'""",
            (BLOCK_BACKOFF_MINUTES,),
        )
        log.warning("maps blocked on cell %s (%s); pausing Maps for %s min", pl["cell_id"], result.reason, BLOCK_BACKOFF_MINUTES)
        raise Deferred(BLOCK_BACKOFF_MINUTES * 60, f"google_block:{result.reason}")

    kept = 0
    for rec in result.records:
        if rec.lat is None or not grid.inside(rec.lat, rec.lng, p["lat"], p["lng"], p["radius_km"]):
            continue
        if profiles.excluded(rec.name, rec.categories, p):
            continue
        business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
        if business_id is None:
            continue  # suppressed
        after_upsert(conn, job.workspace_id, search, business_id)
        kept += 1

    inside_cell = sum(1 for r in result.records if r.lat is not None and grid.contains(cell, r.lat, r.lng))
    # Split a capped cell when its results really fill it. Top-level cells get one zoom-in when capped and
    # at least one result is inside: for some queries ("bank") Google ranks results from a wide area, so
    # few land inside the first, large viewport even though the cell is dense (Phase 2 coverage report).
    # With nothing inside, Google is filling the view from far away (empty countryside): zooming in
    # would only repeat that (seen live in rural Kansas).
    dense = inside_cell >= SPLIT_MIN_INSIDE or (cell.depth == 0 and inside_cell >= 1)
    children = grid.split(cell) if (result.capped and dense) else []
    for child in children:
        if grid.haversine_km(child.lat, child.lng, p["lat"], p["lng"]) <= p["radius_km"] + child.size_m / 1000:
            enqueue_cell(conn, job.workspace_id, search["id"], pl["query"], child, parent_id=pl["cell_id"])
    status = "split" if children else "done"
    conn.execute("UPDATE grid_cells SET status=%s, result_count=%s, note=NULL, updated_at=now() WHERE id=%s",
                 (status, len(result.records), pl["cell_id"]))
    log.info("cell %s q=%r: %s results (%s in cell), %s kept, %s children",
             pl["cell_id"], pl["query"], len(result.records), inside_cell, kept, len(children))
