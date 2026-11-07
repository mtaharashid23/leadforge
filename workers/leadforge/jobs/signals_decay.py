"""signals.decay: once a day per workspace, rescore leads with a recent buying signal so Timing steps down
(14 / 45 / 120 days) even when nothing else touches the lead."""

from __future__ import annotations

from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import rescore
from leadforge.signals import DECAY_WINDOW_DAYS


@handler("signals.decay")
def signals_decay(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    rows = conn.execute(
        """SELECT DISTINCT ON (b.id) b.id, s.params FROM businesses b
             JOIN business_signals g ON g.business_id = b.id
             JOIN search_business sb ON sb.business_id = b.id JOIN searches s ON s.id = sb.search_id
            WHERE b.workspace_id = %s AND b.status <> 'suppressed'
              AND g.observed_at > now() - make_interval(days => %s)
            ORDER BY b.id, s.id DESC""",
        (job.workspace_id, DECAY_WINDOW_DAYS + 5),
    ).fetchall()
    for i, r in enumerate(rows):
        rescore(conn, r["id"], r["params"])
        if i % 200 == 199:
            ctx.heartbeat()
