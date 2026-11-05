"""A worker that lost its lease must not touch the job or its search (review finding #1, #2)."""

import pytest

from leadforge.runner import queue
from leadforge.runner.context import Ctx
from leadforge.runner.main import run_once


def _expire(conn, job_id):
    conn.execute("UPDATE worker_jobs SET locked_until = now() - interval '1 second' WHERE id=%s", (job_id,))


def test_stale_worker_cannot_complete_or_fail_reclaimed_job(conn, make_job):
    make_job()
    [stale] = queue.claim(conn, "worker-a")
    _expire(conn, stale.id)
    [fresh] = queue.claim(conn, "worker-b")

    assert queue.complete(conn, stale) is False
    assert queue.fail(conn, stale, "late failure") is None

    row = conn.execute("SELECT status, locked_by, attempts FROM worker_jobs WHERE id=%s", (fresh.id,)).fetchone()
    assert row == {"status": "running", "locked_by": "worker-b", "attempts": 2}


def test_heartbeat_raises_when_lease_lost(conn, make_job):
    make_job()
    [stale] = queue.claim(conn, "worker-a")
    _expire(conn, stale.id)
    queue.claim(conn, "worker-b")

    with pytest.raises(queue.LeaseLost):
        queue.heartbeat(conn, stale, 60)


def test_stale_worker_cannot_write_search_progress(conn, make_job):
    job = make_job()
    [stale] = queue.claim(conn, "worker-a")
    _expire(conn, stale.id)
    queue.claim(conn, "worker-b")

    ctx = Ctx(conn, stale, 60)
    ctx.progress(3, 3, "stale")
    ctx.finish()

    s = conn.execute("SELECT status, progress FROM searches WHERE id=%s", (job["search_id"],)).fetchone()
    assert s["status"] == "queued" and s["progress"]["done"] == 0


def test_job_that_keeps_crashing_is_reaped_dead(conn, make_job):
    job = make_job(max_attempts=2)
    for worker in ("a", "b"):
        queue.claim(conn, worker)  # worker "crashes": never completes
        _expire(conn, job["id"])

    assert run_once(conn, "c") is False  # nothing claimable; the reaper ran

    row = conn.execute("SELECT status, attempts, last_error FROM worker_jobs WHERE id=%s", (job["id"],)).fetchone()
    assert row["status"] == "dead" and row["attempts"] == 2 and "lease expired" in row["last_error"]
    s = conn.execute("SELECT status, error FROM searches WHERE id=%s", (job["search_id"],)).fetchone()
    assert s["status"] == "failed" and "lease expired" in s["error"]


def test_progress_uses_job_row_not_payload(conn, make_job, workspace_id):
    job = make_job()
    other = conn.execute(
        "INSERT INTO searches (workspace_id, type, created_at, updated_at) VALUES (%s, 'demo', now(), now()) RETURNING id", (workspace_id,)
    ).fetchone()["id"]
    conn.execute("UPDATE worker_jobs SET payload = payload || jsonb_build_object('search_id', %s::bigint) WHERE id=%s", (other, job["id"]))

    assert run_once(conn, "w1") is True

    assert conn.execute("SELECT status FROM searches WHERE id=%s", (job["search_id"],)).fetchone()["status"] == "done"
    assert conn.execute("SELECT status FROM searches WHERE id=%s", (other,)).fetchone()["status"] == "queued"
