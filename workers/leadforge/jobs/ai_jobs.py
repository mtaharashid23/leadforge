"""profile.suggest and ai.fit (spec §6 step 2, §10). Both do useful rule work when AI is off."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from leadforge import profiles
from leadforge.llm import gateway, tasks
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load, rescore

AI_FIT_MAX_PER_SEARCH = 150  # unsure leads judged per search; keeps free-tier quotas safe
AI_FIT_LATE_ROUNDS = 10  # follow-up jobs after rate limits before the rest stays on rule fit
PRIORITY_AI_LATE = 190


@handler("profile.suggest")
def profile_suggest(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    p = conn.execute("SELECT * FROM niche_profiles WHERE id = %s AND workspace_id = %s",
                     (job.payload["profile_id"], job.workspace_id)).fetchone()
    if p is None:
        return
    existing = [*p["keywords"], *p["synonyms"]]
    rules = tasks.rule_suggestions(p["keywords"], existing)
    ai = None
    status = "off"
    if gateway.enabled():
        ai = tasks.ai_suggestions(conn, job.workspace_id, dict(p), job.payload.get("country"))
        status = "ok" if ai is not None else "failed"
        ai = [k for k in (ai or []) if k not in rules]
    conn.execute(
        "UPDATE niche_profiles SET suggestions = %s, updated_at = now() WHERE id = %s",
        (json.dumps({"rules": rules, "ai": ai or [], "ai_status": status, "at": datetime.now(timezone.utc).isoformat()}), p["id"]),
    )


@handler("ai.icebreaker")
def ai_icebreaker(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    biz = conn.execute("SELECT * FROM businesses WHERE id = %s AND workspace_id = %s",
                       (job.payload["business_id"], job.workspace_id)).fetchone()
    if biz is None:
        return
    params = {}
    if job.payload.get("search_id"):
        row = conn.execute("SELECT params FROM searches WHERE id = %s AND workspace_id = %s", (job.payload["search_id"], job.workspace_id)).fetchone()
        params = (row and row["params"]) or {}
    text = tasks.icebreaker(conn, job.workspace_id, dict(biz), profiles.profile(params))
    if text:
        conn.execute("UPDATE businesses SET icebreaker = %s WHERE id = %s",
                     (json.dumps({"text": text, "source": "ai", "at": datetime.now(timezone.utc).isoformat()}), biz["id"]))


@handler("ai.fit")
def ai_fit(ctx: Ctx, job: Job) -> None:
    """After enrichment: ask the AI about leads whose rule fit is unsure (partial or no keyword match)."""
    conn = ctx.conn
    # A late job (after a rate limit) is not tied to the search's lifecycle, so it carries the id in its payload.
    search_id = job.search_id or int(job.payload["search_id"])
    search = load(conn, search_id, job.workspace_id)
    params = search["params"]
    prof = profiles.profile(params)
    if not gateway.enabled() or not prof.get("offer"):
        return
    rows = conn.execute(
        """SELECT b.* FROM search_business sb JOIN businesses b ON b.id = sb.business_id
            WHERE sb.search_id = %s AND b.status <> 'suppressed' AND b.ai_fit IS NULL
              AND COALESCE((b.score_breakdown->'dims'->>'fit')::int, 0) < 5
            ORDER BY b.score DESC LIMIT %s""",
        (search_id, AI_FIT_MAX_PER_SEARCH),
    ).fetchall()
    for biz in rows:
        verdict = tasks.classify_fit(conn, job.workspace_id, dict(biz), {**prof, "ideal_customer": prof.get("ideal_customer")})
        ctx.heartbeat()
        if verdict is None and not gateway.available():
            _queue_late(conn, job, search_id)  # free-tier rate limit: finish the rest after the cooldown
            return
        if verdict is None:
            continue  # this lead's answer was unusable; its rule fit stands
        conn.execute("UPDATE businesses SET ai_fit = %s WHERE id = %s",
                     (json.dumps({**verdict, "at": datetime.now(timezone.utc).isoformat()}), biz["id"]))
        rescore(conn, biz["id"], params)


def _queue_late(conn, job: Job, search_id: int) -> None:
    n = int(job.payload.get("late", 0)) + 1
    if n > AI_FIT_LATE_ROUNDS:
        return
    wait = max(60, int(gateway.cooldown_left()) + 5)
    conn.execute(
        """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, priority, run_after, idempotency_key, created_at, updated_at)
           VALUES (%s, NULL, 'ai.fit', %s, %s, now() + make_interval(secs => %s), %s, now(), now())
           ON CONFLICT (idempotency_key) DO NOTHING""",
        (job.workspace_id, json.dumps({"search_id": search_id, "late": n}), PRIORITY_AI_LATE, wait, f"ai.fit-late:{search_id}:{n}"),
    )
