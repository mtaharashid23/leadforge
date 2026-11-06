"""Steps shared by discovery handlers after a record is merged."""

from __future__ import annotations

from leadforge.jobs.orchestrate import enqueue
from leadforge.runner.searches import rescore

PRIORITY_ENRICH = 150


def after_upsert(conn, workspace_id: int, search: dict, business_id: int) -> None:
    """Rescore, and queue a website check for any lead that has a site but was never checked —
    including leads first found by a source without a website (the key de-duplicates)."""
    rescore(conn, business_id, search["params"]["keywords"])
    row = conn.execute("SELECT website, enrich_status, enrich_note FROM businesses WHERE id = %s", (business_id,)).fetchone()
    if row and row["website"] and (row["enrich_status"] == "pending" or row["enrich_note"] == "no website"):
        conn.execute("UPDATE businesses SET enrich_status='pending', enrich_note=NULL WHERE id=%s AND enrich_status <> 'done'", (business_id,))
        enqueue(conn, workspace_id, search["id"], "enrich.site", {"search_id": search["id"], "business_id": business_id},
                PRIORITY_ENRICH, key=f"enrich:{search['id']}:{business_id}")
