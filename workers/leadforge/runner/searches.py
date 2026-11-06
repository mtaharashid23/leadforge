"""Search-level bookkeeping shared by all handlers: params, progress, completion (spec §23.6)."""

from __future__ import annotations

import json
from typing import Any

import psycopg

from leadforge.scoring.score import MODEL_VERSION, score

DISCOVERY_TYPES = ("search.orchestrate", "maps.cell", "osm.area")


def load(conn: psycopg.Connection, search_id: int, workspace_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM searches WHERE id = %s AND workspace_id = %s", (search_id, workspace_id)).fetchone()
    if row is None:
        raise LookupError(f"search {search_id} not found in workspace {workspace_id}")
    return row


def refresh_progress(conn: psycopg.Connection, search_id: int) -> None:
    """Recompute the persisted progress snapshot the dashboard streams over SSE."""
    stats = conn.execute(
        """SELECT
             count(*) AS total,
             count(*) FILTER (WHERE status IN ('done','dead','failed')) AS done,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = ANY(%(disc)s)) AS discovering,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = 'enrich.site') AS enriching
           FROM worker_jobs WHERE search_id = %(id)s""",
        {"id": search_id, "disc": list(DISCOVERY_TYPES)},
    ).fetchone()
    leads = conn.execute(
        """SELECT count(*) AS found,
                  count(*) FILTER (WHERE b.enrich_status IN ('done','failed','skipped')) AS enriched,
                  count(*) FILTER (WHERE b.email IS NOT NULL) AS with_email
             FROM search_business sb JOIN businesses b ON b.id = sb.business_id
            WHERE sb.search_id = %s""",
        (search_id,),
    ).fetchone()
    blocked = conn.execute("SELECT count(*) AS n FROM grid_cells WHERE search_id = %s AND status = 'blocked'", (search_id,)).fetchone()["n"]
    stage = "discovering" if stats["discovering"] else "enriching" if stats["enriching"] else "done"
    message = {
        "discovering": f"Searching sources · {leads['found']} businesses so far",
        "enriching": f"Checking websites · {leads['enriched']}/{leads['found']}",
        "done": f"{leads['found']} businesses · {leads['with_email']} with email",
    }[stage]
    if blocked:
        message += f" · Google paused {blocked} area(s), backing off"
    progress = {
        "done": stats["done"], "total": stats["total"], "message": message, "stage": stage,
        "found": leads["found"], "enriched": leads["enriched"], "with_email": leads["with_email"], "blocked_cells": blocked,
    }
    conn.execute(
        """UPDATE searches SET progress = %s, status = CASE WHEN status = 'queued' THEN 'running' ELSE status END,
                  started_at = COALESCE(started_at, now()), updated_at = now()
            WHERE id = %s AND type = 'leads' AND status IN ('queued', 'running')""",
        (json.dumps(progress), search_id),
    )


def maybe_finish(conn: psycopg.Connection, search_id: int) -> bool:
    """Mark a leads search done once no job for it is queued or running. Call after the job's own
    completion is committed, so the last finisher always sees every other job settled."""
    cur = conn.execute(
        """UPDATE searches SET status = 'done', finished_at = now(), updated_at = now(),
                  progress = progress || '{"stage": "done"}'::jsonb
            WHERE id = %(id)s AND type = 'leads' AND status IN ('queued', 'running')
              AND NOT EXISTS (SELECT 1 FROM worker_jobs WHERE search_id = %(id)s AND status IN ('queued', 'running'))""",
        {"id": search_id},
    )
    return cur.rowcount == 1


def rescore(conn: psycopg.Connection, business_id: int, keywords: list[str]) -> int:
    biz = conn.execute("SELECT * FROM businesses WHERE id = %s", (business_id,)).fetchone()
    contacts = conn.execute("SELECT kind, value FROM business_contacts WHERE business_id = %s", (business_id,)).fetchall()
    total, parts = score(biz, contacts, keywords)
    conn.execute(
        "UPDATE businesses SET score = %s, score_breakdown = %s, updated_at = now() WHERE id = %s",
        (total, json.dumps({**parts, "model": MODEL_VERSION}), business_id),
    )
    return total
