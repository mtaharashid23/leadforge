"""What a job handler may touch: progress on its own search, and its own lease.

The search is always the job row's `search_id` within the job's `workspace_id` (never a value
from the payload), and every write is fenced on the lease this worker still holds.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import psycopg

from leadforge.runner import queue
from leadforge.runner.queue import FENCE, Job

_OWNS_JOB = f"EXISTS (SELECT 1 FROM worker_jobs WHERE id = %(id)s AND {FENCE})"


@dataclass
class Ctx:
    conn: psycopg.Connection
    job: Job
    lease_seconds: int

    def heartbeat(self) -> None:
        """Extend the lease. Raises queue.LeaseLost if another worker took the job over."""
        queue.heartbeat(self.conn, self.job, self.lease_seconds)

    def _params(self) -> dict:
        return {**queue.fence_params(self.job), "search": self.job.search_id, "ws": self.job.workspace_id}

    def progress(self, done: int, total: int, message: str | None = None) -> None:
        if self.job.search_id is None:
            return
        self.conn.execute(
            f"""UPDATE searches
                   SET status = 'running', progress = %(progress)s, started_at = COALESCE(started_at, now()), updated_at = now()
                 WHERE id = %(search)s AND workspace_id = %(ws)s AND status IN ('queued', 'running') AND {_OWNS_JOB}""",
            {**self._params(), "progress": json.dumps({"done": done, "total": total, "message": message})},
        )

    def finish(self) -> None:
        if self.job.search_id is None:
            return
        self.conn.execute(
            f"""UPDATE searches SET status = 'done', finished_at = now(), updated_at = now()
                 WHERE id = %(search)s AND workspace_id = %(ws)s AND status IN ('queued', 'running') AND {_OWNS_JOB}""",
            self._params(),
        )
