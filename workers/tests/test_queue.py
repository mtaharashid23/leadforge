import threading

from conftest import connect

from leadforge.runner import queue
from leadforge.runner.main import run_once


def test_claim_marks_running_and_leases(conn, make_job):
    job = make_job()

    claimed = queue.claim(conn, "w1", limit=1, lease_seconds=60)

    assert [j.id for j in claimed] == [job["id"]]
    row = conn.execute("SELECT status, locked_by, attempts, locked_until > now() AS leased FROM worker_jobs WHERE id=%s", (job["id"],)).fetchone()
    assert row == {"status": "running", "locked_by": "w1", "attempts": 1, "leased": True}
    assert queue.claim(conn, "w2") == []


def test_concurrent_claims_do_not_overlap(conn, make_job):
    for _ in range(10):
        make_job()
    results: dict[str, list[int]] = {}

    def worker(name: str) -> None:
        c = connect()
        got: list[int] = []
        while batch := queue.claim(c, name, limit=2):
            got += [j.id for j in batch]
        results[name] = got
        c.close()

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    a, b = results["w0"], results["w1"]
    assert set(a).isdisjoint(b)
    assert len(a) + len(b) == 10


def test_expired_lease_is_reclaimed(conn, make_job):
    job = make_job()
    queue.claim(conn, "dead-worker")
    conn.execute("UPDATE worker_jobs SET locked_until = now() - interval '1 second' WHERE id=%s", (job["id"],))

    reclaimed = queue.claim(conn, "w2")

    assert [j.id for j in reclaimed] == [job["id"]]
    assert reclaimed[0].locked_by == "w2"
    assert reclaimed[0].attempts == 2


def test_fail_schedules_retry_with_backoff(conn, make_job):
    make_job()
    [job] = queue.claim(conn, "w1")

    status = queue.fail(conn, job, "boom")

    assert status == "queued"
    row = conn.execute(
        "SELECT status, last_error, locked_by, EXTRACT(EPOCH FROM (run_after - now())) AS wait FROM worker_jobs WHERE id=%s", (job.id,)
    ).fetchone()
    assert row["status"] == "queued" and row["last_error"] == "boom" and row["locked_by"] is None
    assert 8 <= float(row["wait"]) <= 11  # 5 * 2**1 = 10s


def test_job_goes_dead_and_search_fails(conn, make_job):
    job = make_job("test.always_fails", {}, max_attempts=2)

    for _ in range(2):
        conn.execute("UPDATE worker_jobs SET run_after = now() WHERE id=%s", (job["id"],))
        assert run_once(conn, "w1") is True

    row = conn.execute("SELECT status, attempts FROM worker_jobs WHERE id=%s", (job["id"],)).fetchone()
    assert row == {"status": "dead", "attempts": 2}
    search = conn.execute("SELECT status, error, finished_at FROM searches WHERE id=%s", (job["search_id"],)).fetchone()
    assert search["status"] == "failed"
    assert "unknown job type" in search["error"]
    assert search["finished_at"] is not None


def test_run_once_returns_false_when_idle(conn):
    assert run_once(conn, "w1") is False


def test_older_search_finishes_before_a_newer_search_takes_the_worker(conn, make_job):
    """Priorities order work inside one search; across searches the one started first goes first,
    so a newer search's Google cells never starve an older search's website checks."""
    older = make_job("enrich.site", {"business_id": 1})
    conn.execute("UPDATE worker_jobs SET priority = 150 WHERE id = %s", (older["id"],))
    newer = make_job("maps.cell", {"query": "x"})
    conn.execute("UPDATE worker_jobs SET priority = 100 WHERE id = %s", (newer["id"],))
    loose = make_job("profile.suggest", {}, with_search=False)  # no search: quick, user is waiting

    order = [queue.claim(conn, "w1")[0].id for _ in range(3)]

    assert order == [loose["id"], older["id"], newer["id"]]
