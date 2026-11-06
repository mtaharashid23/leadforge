"""feedback.learn: retrain from the workspace's labels, then rescore its open leads (spec §10)."""

from __future__ import annotations

from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import rescore
from leadforge.scoring import learn


@handler("feedback.learn")
def feedback_learn(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    ws = job.workspace_id
    learn.train(conn, ws, None)
    if job.payload.get("profile_id"):
        learn.train(conn, ws, int(job.payload["profile_id"]))
    ctx.heartbeat()
    # Each lead is rescored with the params (keywords + profile) of the latest search that found it.
    rows = conn.execute(
        """SELECT DISTINCT ON (b.id) b.id, s.params FROM businesses b
             JOIN search_business sb ON sb.business_id = b.id JOIN searches s ON s.id = sb.search_id
            WHERE b.workspace_id = %s AND b.status <> 'suppressed'
            ORDER BY b.id, s.id DESC""",
        (ws,),
    ).fetchall()
    for i, r in enumerate(rows):
        rescore(conn, r["id"], r["params"])
        if i % 200 == 199:
            ctx.heartbeat()
