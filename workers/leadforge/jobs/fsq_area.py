"""fsq.area: Foursquare OS Places for the search circle, from the local country extract (spec §4.2).

The first search in a country downloads that country's extract (a few minutes, once); an extract older
than FSQ_MAX_AGE_DAYS is refreshed. Without HF_TOKEN the source is skipped with a note on the search.
"""

from __future__ import annotations

import logging
import time

from leadforge import profiles
from leadforge.connectors.fsq import extract
from leadforge.connectors.fsq import query as fsq
from leadforge import signals
from leadforge.jobs.common import after_upsert
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

log = logging.getLogger("leadforge.fsq")
LOCK_WAIT_S = 2.0


def _note(conn, search_id: int, text: str | None) -> None:
    conn.execute(
        """UPDATE searches SET progress = CASE WHEN %(t)s::text IS NULL THEN progress - 'fsq_note'
                  ELSE progress || jsonb_build_object('fsq_note', %(t)s::text) END WHERE id = %(id)s""",
        {"t": text, "id": search_id},
    )


def ensure_extract(ctx: Ctx, country: str, search_id: int) -> bool:
    """Make sure data/fsq/<CC>.parquet exists and is fresh. One worker downloads a country at a time
    (advisory lock); the others wait, keeping their own leases alive, then use the result."""
    path = fsq.extract_path(country)
    if not extract.is_stale(path):
        return True
    tok = extract.token()
    if not tok:
        if path.is_file():
            return True  # stale but usable; no token to refresh it
        _note(ctx.conn, search_id, f"Foursquare data for {country.upper()} is not downloaded (HF_TOKEN not set)")
        return False
    key = f"fsq-extract:{country.upper()}"
    while not ctx.conn.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS ok", (key,)).fetchone()["ok"]:
        ctx.heartbeat()
        time.sleep(LOCK_WAIT_S)
    try:
        if not extract.is_stale(path):
            return True  # another worker just downloaded it
        _note(ctx.conn, search_id, f"Downloading Foursquare data for {country.upper()} (first time, a few minutes)")
        try:
            _, rows, release = extract.download(country, tok, keepalive=ctx.heartbeat)
        except extract.ExtractError as exc:
            log.warning("foursquare extract for %s failed: %s", country, exc)
            _note(ctx.conn, search_id, f"Foursquare download for {country.upper()} failed; searched without it")
            return path.is_file()
        log.info("foursquare %s: %s open places (release %s)", country.upper(), rows, release)
        _note(ctx.conn, search_id, None)
        return True
    finally:
        ctx.conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (key,))


@handler("fsq.area")
def fsq_area(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    if not p.get("country") or not ensure_extract(ctx, p["country"], job.search_id):
        return
    records = [r for r in fsq.search(p["country"], p["lat"], p["lng"], p["radius_km"] * 1000, profiles.all_terms(p))
               if not profiles.excluded(r.name, r.categories, p)]
    ctx.heartbeat()
    for rec in records:
        business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
        if business_id is not None:
            signals.from_listing(conn, job.workspace_id, business_id, rec)  # opening/listing date, if published
            after_upsert(conn, job.workspace_id, search, business_id)
