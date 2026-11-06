"""resolve.fuzzy / resolve.merge / resolve.unmerge (spec §9 step 4). Manual merge and undo come from the
review queue in the UI as jobs, so there is a single merge implementation (resolve/fuzzy.py)."""

from __future__ import annotations

from leadforge.resolve import fuzzy
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load


@handler("resolve.fuzzy")
def resolve_fuzzy(ctx: Ctx, job: Job) -> None:
    load(ctx.conn, job.search_id, job.workspace_id)  # workspace guard
    r = fuzzy.run(ctx.conn, job.workspace_id, job.search_id)
    ctx.conn.execute(
        """UPDATE searches SET progress = progress || jsonb_build_object('dedupe',
                  jsonb_build_object('pairs', %s::int, 'auto_merged', %s::int, 'queued', %s::int)), updated_at = now()
            WHERE id = %s""",
        (r.pairs, r.auto_merged, r.queued, job.search_id),
    )


@handler("resolve.merge")
def resolve_merge(ctx: Ctx, job: Job) -> None:
    fuzzy.merge_candidate(ctx.conn, job.workspace_id, int(job.payload["candidate_id"]), job.payload.get("user_id"))


@handler("resolve.unmerge")
def resolve_unmerge(ctx: Ctx, job: Job) -> None:
    fuzzy.unmerge(ctx.conn, job.workspace_id, int(job.payload["merge_log_id"]))
