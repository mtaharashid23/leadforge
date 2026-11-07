"""Steps shared by discovery handlers after a record is merged."""

from __future__ import annotations

from datetime import datetime, timezone

from leadforge import signals
from leadforge.jobs.orchestrate import enqueue
from leadforge.jobs.registry_jobs import queue_lookup
from leadforge.runner.searches import rescore

PRIORITY_ENRICH = 150
PRIORITY_VERIFY = 160


def after_upsert(conn, workspace_id: int, search: dict, business_id: int) -> None:
    """Rescore, and queue a website check for any lead that has a site but was never checked —
    including leads first found by a source without a website (the key de-duplicates)."""
    signals.from_rerun(conn, workspace_id, business_id, search)
    rescore(conn, business_id, search["params"])
    queue_lookup(conn, workspace_id, search, business_id)
    row = conn.execute("SELECT website, enrich_status, enrich_note FROM businesses WHERE id = %s", (business_id,)).fetchone()
    if row and row["website"] and (row["enrich_status"] == "pending" or row["enrich_note"] == "no website"):
        conn.execute("UPDATE businesses SET enrich_status='pending', enrich_note=NULL WHERE id=%s AND enrich_status <> 'done'", (business_id,))
        enqueue(conn, workspace_id, search["id"], "enrich.site", {"search_id": search["id"], "business_id": business_id},
                PRIORITY_ENRICH, key=f"enrich:{search['id']}:{business_id}")
    elif row and row["enrich_status"] != "pending":
        queue_verify(conn, workspace_id, search["id"], business_id, "source")  # e.g. an OSM email, no site to crawl


def queue_verify(conn, workspace_id: int, search_id: int, business_id: int, reason: str, *, linked: bool = True) -> None:
    """Verify the lead's emails once they are all collected. `reason` keeps one job per collection
    point (source merge vs. website crawl) so a later crawl that adds emails is verified too."""
    if conn.execute("SELECT 1 FROM business_contacts WHERE business_id = %s AND kind = 'email' AND verdict IS NULL",
                    (business_id,)).fetchone() is None:
        return
    # linked=False (watch re-checks): the job only borrows the search's params and does not reopen it.
    enqueue(conn, workspace_id, search_id if linked else None, "enrich.verify", {"search_id": search_id, "business_id": business_id},
            PRIORITY_VERIFY, key=f"verify:{search_id}:{business_id}:{reason}" + ("" if linked else f":watch:{datetime.now(timezone.utc).date()}"))
