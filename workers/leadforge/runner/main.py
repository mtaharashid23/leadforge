"""Worker loop: reap → claim → run handler → complete / fail. Stops gracefully on SIGTERM/SIGINT."""

from __future__ import annotations

import logging
import signal
import time

import psycopg
from psycopg.rows import dict_row

import leadforge.jobs  # noqa: F401  (registers handlers)
from leadforge.runner import queue, registry
from leadforge.runner.config import Config
from leadforge.runner.context import Ctx

log = logging.getLogger("leadforge.worker")


def run_once(conn: psycopg.Connection, worker_id: str, lease_seconds: int = 60) -> bool:
    """Reap dead leases, then claim and run at most one job. Returns False when idle."""
    if reaped := queue.reap(conn):
        log.warning("reaped %s job(s) whose final attempt lost its lease", reaped)

    jobs = queue.claim(conn, worker_id, limit=1, lease_seconds=lease_seconds)
    if not jobs:
        return False
    job = jobs[0]
    log.info("job %s (%s) attempt %s/%s", job.id, job.type, job.attempts, job.max_attempts)
    try:
        registry.get(job.type)(Ctx(conn, job, lease_seconds), job)
    except queue.LeaseLost:
        log.warning("job %s: lease lost to another worker; abandoning without writing", job.id)
    except Exception as exc:  # noqa: BLE001 — any handler error is a job failure
        error = str(exc) if isinstance(exc, registry.UnknownJobType) else f"{type(exc).__name__}: {exc}"
        log.warning("job %s failed: %s", job.id, error, exc_info=log.isEnabledFor(logging.DEBUG))
        status = queue.fail(conn, job, error)
        if status == "dead" and job.search_id is not None:
            queue.fail_search(conn, job.search_id, job.workspace_id, error)
        elif status is None:
            log.warning("job %s: lease lost before the failure could be recorded", job.id)
    else:
        if not queue.complete(conn, job):
            log.warning("job %s: finished but lease was lost; the new owner decides the outcome", job.id)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = Config.from_env()
    stopping = False

    def stop(signum, _frame):
        nonlocal stopping
        log.info("signal %s received, finishing current job then exiting", signum)
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    log.info("worker %s starting", cfg.worker_id)
    while not stopping:
        try:
            with psycopg.connect(cfg.database_url, autocommit=True, row_factory=dict_row) as conn:
                while not stopping:
                    if not run_once(conn, cfg.worker_id, cfg.lease_seconds):
                        time.sleep(cfg.idle_sleep)
        except Exception:  # noqa: BLE001 — never let one bad query stop the queue from draining
            log.exception("worker loop error; reconnecting in 5s")
            time.sleep(5)
    log.info("worker %s stopped", cfg.worker_id)


if __name__ == "__main__":
    main()
