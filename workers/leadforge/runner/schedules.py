"""Start saved searches that are due (spec §19 Phase 3: schedules + new-only).

The worker loop calls `run_due` about once a minute, so no separate scheduler process is needed. Each due
row becomes a normal leads search (with the profile's *current* version copied in, like a manual search),
and next_run_at moves forward by the frequency. FOR UPDATE SKIP LOCKED keeps two workers from starting
the same run.
"""

from __future__ import annotations

import json
import logging

import psycopg

log = logging.getLogger("leadforge.schedules")
STEP = {"daily": "1 day", "weekly": "7 days", "monthly": "1 month"}


def profile_snapshot(conn, profile_id: int | None, workspace_id: int) -> dict | None:
    if not profile_id:
        return None
    p = conn.execute("SELECT * FROM niche_profiles WHERE id = %s AND workspace_id = %s", (profile_id, workspace_id)).fetchone()
    if p is None:
        return None
    return {"id": p["id"], "name": p["name"], "offer": p["offer"], "ideal_customer": p["ideal_customer"], "version": p["version"],
            "synonyms": p["synonyms"], "exclusions": p["exclusions"], "need_signals": p["need_signals"]}


def run_due(conn: psycopg.Connection, limit: int = 5) -> list[int]:
    started: list[int] = []
    with conn.transaction():
        due = conn.execute(
            """SELECT * FROM saved_searches WHERE active AND next_run_at <= now()
                ORDER BY next_run_at LIMIT %s FOR UPDATE SKIP LOCKED""",
            (limit,),
        ).fetchall()
        for s in due:
            params = dict(s["params"])
            params["profile"] = profile_snapshot(conn, s["profile_id"], s["workspace_id"])
            search_id = conn.execute(
                """INSERT INTO searches (workspace_id, user_id, type, params, profile_id, saved_search_id, created_at, updated_at)
                   VALUES (%s, %s, 'leads', %s, %s, %s, now(), now()) RETURNING id""",
                (s["workspace_id"], s["user_id"], json.dumps(params), params["profile"] and s["profile_id"], s["id"]),
            ).fetchone()["id"]
            conn.execute(
                """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at)
                   VALUES (%s, %s, 'search.orchestrate', %s, now(), now())""",
                (s["workspace_id"], search_id, json.dumps({"search_id": search_id})),
            )
            # Skip missed slots (machine was off): the next run is one step after now, not a burst of catch-ups.
            conn.execute(
                f"""UPDATE saved_searches SET last_search_id = %s, updated_at = now(),
                          next_run_at = GREATEST(next_run_at + interval '{STEP[s["frequency"]]}', now() + interval '{STEP[s["frequency"]]}' - interval '1 hour')
                    WHERE id = %s""",
                (search_id, s["id"]),
            )
            started.append(search_id)
            log.info("saved search %s (%s) started search %s", s["id"], s["name"], search_id)
    return started
