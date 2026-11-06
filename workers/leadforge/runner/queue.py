"""Postgres work queue over the `worker_jobs` table (spec §12, contracts/job-types.json).

Claiming uses FOR UPDATE SKIP LOCKED plus a lease (`locked_until`). A worker that dies stops
heartbeating, the lease expires, and another worker reclaims the job.

Fencing: every write a worker makes after claiming is conditioned on (status='running',
locked_by, attempts) matching what it claimed. `attempts` increases on every claim, so a stale
worker whose lease was taken over can never complete, fail, heartbeat or report progress.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

BACKOFF_BASE_SECONDS = 5
BACKOFF_MAX_SECONDS = 600
LEASE_EXPIRED_ERROR = "lease expired: the worker stopped (crash, kill or timeout) on its final attempt"

# Job types whose death means the whole search failed. A dead discovery/enrichment job in a leads
# search only loses that slice; the search still finishes with what the other jobs found.
FAIL_SEARCH_ON_DEAD = frozenset({"search.orchestrate"})


def should_fail_search(conn: psycopg.Connection, job_type: str, search_id: int) -> bool:
    """A dead job fails its search unless it is one slice of a leads search (spec §23.6)."""
    if job_type in FAIL_SEARCH_ON_DEAD:
        return True
    row = conn.execute("SELECT type FROM searches WHERE id = %s", (search_id,)).fetchone()
    return row is not None and row["type"] != "leads"


class Deferred(Exception):
    """Run this job again later (e.g. a remote asked us to slow down). Counts as an attempt."""

    def __init__(self, delay_seconds: int, reason: str):
        super().__init__(reason)
        self.delay_seconds = delay_seconds
        self.reason = reason


class LeaseLost(RuntimeError):
    """This worker no longer owns the job; stop working on it immediately."""


@dataclass(frozen=True)
class Job:
    id: int
    workspace_id: int
    search_id: int | None
    type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    locked_by: str | None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Job":
        return cls(**{k: row[k] for k in cls.__dataclass_fields__})


FENCE = "status = 'running' AND locked_by = %(worker)s AND attempts = %(attempts)s"


def fence_params(job: Job) -> dict[str, Any]:
    return {"id": job.id, "worker": job.locked_by, "attempts": job.attempts}


_CLAIM_SQL = """
UPDATE worker_jobs
   SET status = 'running', locked_by = %(worker)s,
       locked_until = now() + make_interval(secs => %(lease)s),
       attempts = attempts + 1, updated_at = now()
 WHERE id IN (
        SELECT id FROM worker_jobs
         WHERE (status = 'queued' AND run_after <= now())
            OR (status = 'running' AND locked_until < now() AND attempts < max_attempts)
         ORDER BY search_id NULLS FIRST, priority, id  -- oldest search first; priority orders work inside it
         FOR UPDATE SKIP LOCKED
         LIMIT %(limit)s)
RETURNING *
"""


def claim(conn: psycopg.Connection, worker_id: str, limit: int = 1, lease_seconds: int = 60) -> list[Job]:
    rows = conn.execute(_CLAIM_SQL, {"worker": worker_id, "lease": lease_seconds, "limit": limit}).fetchall()
    return sorted((Job.from_row(r) for r in rows), key=lambda j: j.id)


def reap(conn: psycopg.Connection) -> list[int]:
    """Expired leases on the final attempt become `dead` (failing their search when that job type
    owns the search). Returns the affected search ids so the caller can run search bookkeeping."""
    rows = conn.execute(
        """UPDATE worker_jobs
              SET status = 'dead', last_error = %(err)s, locked_by = NULL, locked_until = NULL, updated_at = now()
            WHERE id IN (SELECT id FROM worker_jobs
                          WHERE status = 'running' AND locked_until < now() AND attempts >= max_attempts
                          FOR UPDATE SKIP LOCKED)
        RETURNING search_id, workspace_id, type""",
        {"err": LEASE_EXPIRED_ERROR},
    ).fetchall()
    for r in rows:
        if r["search_id"] is not None and should_fail_search(conn, r["type"], r["search_id"]):
            fail_search(conn, r["search_id"], r["workspace_id"], LEASE_EXPIRED_ERROR)
    return sorted({r["search_id"] for r in rows if r["search_id"] is not None})


def heartbeat(conn: psycopg.Connection, job: Job, lease_seconds: int = 60) -> None:
    cur = conn.execute(
        f"UPDATE worker_jobs SET locked_until = now() + make_interval(secs => %(lease)s), updated_at = now() WHERE id = %(id)s AND {FENCE}",
        {**fence_params(job), "lease": lease_seconds},
    )
    if cur.rowcount == 0:
        raise LeaseLost(f"job {job.id}: lease lost")


def complete(conn: psycopg.Connection, job: Job) -> bool:
    cur = conn.execute(
        f"UPDATE worker_jobs SET status = 'done', locked_by = NULL, locked_until = NULL, updated_at = now() WHERE id = %(id)s AND {FENCE}",
        fence_params(job),
    )
    return cur.rowcount == 1


def backoff_seconds(attempts: int) -> int:
    return min(BACKOFF_BASE_SECONDS * 2**attempts, BACKOFF_MAX_SECONDS)


def fail(conn: psycopg.Connection, job: Job, error: str) -> str | None:
    """Record a failure. Returns 'queued' (retry later), 'dead', or None if the lease was lost."""
    status = "queued" if job.attempts < job.max_attempts else "dead"
    cur = conn.execute(
        f"""UPDATE worker_jobs
               SET status = %(status)s::text, last_error = %(error)s, locked_by = NULL, locked_until = NULL,
                   run_after = CASE WHEN %(status)s::text = 'queued' THEN now() + make_interval(secs => %(wait)s) ELSE run_after END,
                   updated_at = now()
             WHERE id = %(id)s AND {FENCE}""",
        {**fence_params(job), "status": status, "error": error[:2000], "wait": backoff_seconds(job.attempts)},
    )
    return status if cur.rowcount == 1 else None


def defer(conn: psycopg.Connection, job: Job, delay_seconds: int, reason: str) -> str | None:
    """Re-queue after a fixed delay (until max_attempts, then dead). None if the lease was lost."""
    status = "queued" if job.attempts < job.max_attempts else "dead"
    cur = conn.execute(
        f"""UPDATE worker_jobs
               SET status = %(status)s::text, last_error = %(error)s, locked_by = NULL, locked_until = NULL,
                   run_after = now() + make_interval(secs => %(wait)s), updated_at = now()
             WHERE id = %(id)s AND {FENCE}""",
        {**fence_params(job), "status": status, "error": f"deferred: {reason}"[:2000], "wait": delay_seconds},
    )
    return status if cur.rowcount == 1 else None


def fail_search(conn: psycopg.Connection, search_id: int, workspace_id: int, error: str) -> None:
    conn.execute(
        """UPDATE searches SET status = 'failed', error = %s, finished_at = now(), updated_at = now()
            WHERE id = %s AND workspace_id = %s AND status IN ('queued', 'running')""",
        (error[:2000], search_id, workspace_id),
    )
