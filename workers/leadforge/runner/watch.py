"""Weekly re-check of leads in the pipeline (Phase 4 Task 5): shortlisted (kept, not contacted yet),
contacted and replied leads with a website get one polite re-crawl a week, so the drawer and the
notification bell can say what changed (rebuilt site, new contacts, offline, hiring). The jobs are
enrich.site jobs not tied to a search, at the lowest priority, a few per minute."""

from __future__ import annotations

WATCH_EVERY_DAYS = 7
PRIORITY_WATCH = 230


def queue_due(conn, limit: int = 5) -> int:
    rows = conn.execute(
        """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, priority, idempotency_key, created_at, updated_at)
           SELECT b.workspace_id, NULL, 'enrich.site',
                  jsonb_build_object('search_id', (SELECT max(sb.search_id) FROM search_business sb WHERE sb.business_id = b.id),
                                     'business_id', b.id, 'watch', true),
                  %(prio)s, 'watch:' || b.id || ':' || to_char(now(), 'IYYY-IW'), now(), now()
             FROM businesses b
            WHERE b.website IS NOT NULL
              AND (b.status IN ('contacted', 'replied')
                   OR (b.status = 'new' AND EXISTS (SELECT 1 FROM lead_feedback f WHERE f.business_id = b.id AND f.label = 'keep')))
              AND (b.watch_checked_at IS NULL OR b.watch_checked_at < now() - make_interval(days => %(every)s))
              AND EXISTS (SELECT 1 FROM search_business sb WHERE sb.business_id = b.id)
              AND NOT EXISTS (SELECT 1 FROM worker_jobs j WHERE j.type = 'enrich.site' AND j.status IN ('queued', 'running')
                                AND (j.payload->>'business_id')::bigint = b.id)
            ORDER BY b.watch_checked_at NULLS FIRST, b.id
            LIMIT %(limit)s
           ON CONFLICT (idempotency_key) DO NOTHING RETURNING id""",
        {"prio": PRIORITY_WATCH, "every": WATCH_EVERY_DAYS, "limit": limit},
    ).fetchall()
    return len(rows)
