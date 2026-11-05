from leadforge.runner.main import run_once


def test_demo_handler_reports_progress_to_done(conn, make_job):
    job = make_job("demo.count", {"steps": 4, "step_seconds": 0})

    assert run_once(conn, "w1") is True

    assert conn.execute("SELECT status FROM worker_jobs WHERE id=%s", (job["id"],)).fetchone()["status"] == "done"
    s = conn.execute("SELECT status, progress, started_at, finished_at FROM searches WHERE id=%s", (job["search_id"],)).fetchone()
    assert s["status"] == "done"
    assert s["progress"]["done"] == 4 and s["progress"]["total"] == 4
    assert s["started_at"] is not None and s["finished_at"] is not None


def test_unknown_type_fails(conn, make_job):
    job = make_job("nope.nothing", {})

    assert run_once(conn, "w1") is True

    row = conn.execute("SELECT status, last_error FROM worker_jobs WHERE id=%s", (job["id"],)).fetchone()
    assert row["status"] == "queued"  # retried later until max_attempts
    assert "unknown job type" in row["last_error"]
