"""Worker loop: reap → claim → run handler → complete / fail. Stops gracefully on SIGTERM/SIGINT."""

from __future__ import annotations

import logging
import signal
import time

import psycopg
from psycopg.rows import dict_row

import leadforge.jobs  # noqa: F401  (registers handlers)
from leadforge import signals
from leadforge.runner import queue, registry, schedules, searches, watch
from leadforge.runner.config import Config
from leadforge.runner.context import Ctx

SCHEDULE_EVERY_S = 60
log = logging.getLogger("leadforge.worker")


def run_once(conn: psycopg.Connection, worker_id: str, lease_seconds: int = 60) -> bool:
    """Reap dead leases, then claim and run at most one job. Returns False when idle."""
    for search_id in queue.reap(conn):
        log.warning("reaped a job whose final attempt lost its lease (search %s)", search_id)
        _after_job(conn, search_id)

    jobs = queue.claim(conn, worker_id, limit=1, lease_seconds=lease_seconds)
    if not jobs:
        return False
    job = jobs[0]
    log.info("job %s (%s) attempt %s/%s", job.id, job.type, job.attempts, job.max_attempts)
    try:
        registry.get(job.type)(Ctx(conn, job, lease_seconds), job)
    except queue.LeaseLost:
        log.warning("job %s: lease lost to another worker; abandoning without writing", job.id)
    except queue.Deferred as d:
        status = queue.defer(conn, job, d.delay_seconds, d.reason)
        log.info("job %s deferred %ss (%s) -> %s", job.id, d.delay_seconds, d.reason, status)
        if status == "dead" and job.search_id is not None and queue.should_fail_search(conn, job.type, job.search_id):
            queue.fail_search(conn, job.search_id, job.workspace_id, d.reason)
    except Exception as exc:  # noqa: BLE001 — any handler error is a job failure
        error = str(exc) if isinstance(exc, registry.UnknownJobType) else f"{type(exc).__name__}: {exc}"
        log.warning("job %s failed: %s", job.id, error, exc_info=log.isEnabledFor(logging.DEBUG))
        status = queue.fail(conn, job, error)
        if status == "dead" and job.search_id is not None and queue.should_fail_search(conn, job.type, job.search_id):
            queue.fail_search(conn, job.search_id, job.workspace_id, error)
        elif status is None:
            log.warning("job %s: lease lost before the failure could be recorded", job.id)
    else:
        if not queue.complete(conn, job):
            log.warning("job %s: finished but lease was lost; the new owner decides the outcome", job.id)
    if job.search_id is not None:
        _after_job(conn, job.search_id)
    return True


def _after_job(conn: psycopg.Connection, search_id: int) -> None:
    """Runs after the job's own outcome is committed, so the last job to settle finishes the search."""
    try:
        searches.refresh_progress(conn, search_id)
        searches.maybe_finish(conn, search_id)
    except Exception:  # noqa: BLE001 — bookkeeping must never take the worker down
        log.exception("search %s: progress bookkeeping failed", search_id)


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
    last_schedule_check = 0.0
    while not stopping:
        try:
            with psycopg.connect(cfg.database_url, autocommit=True, row_factory=dict_row) as conn:
                while not stopping:
                    if time.monotonic() - last_schedule_check >= SCHEDULE_EVERY_S:
                        last_schedule_check = time.monotonic()
                        try:
                            schedules.run_due(conn)
                            signals.queue_decay(conn)  # idempotent: once a day per workspace
                            watch.queue_due(conn)  # a few pipeline leads per minute, each once a week
                        except Exception:  # noqa: BLE001 - a bad schedule row must not stop the queue
                            log.exception("starting scheduled searches failed")
                    if not run_once(conn, cfg.worker_id, cfg.lease_seconds):
                        time.sleep(cfg.idle_sleep)
        except Exception:  # noqa: BLE001 — never let one bad query stop the queue from draining
            log.exception("worker loop error; reconnecting in 5s")
            time.sleep(5)
    log.info("worker %s stopped", cfg.worker_id)


if __name__ == "__main__":
    main()
