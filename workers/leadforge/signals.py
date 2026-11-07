"""Buying signals (spec §10 Timing, Phase 4): dated, evidence-linked facts such as a job post, a newly
created listing or a changed website. Producers call `record()`; scoring reads `for_business()`."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

# Kinds that say "now is a good time"; the others (reviews, closed) feed other dimensions.
TIMING_KINDS = frozenset({"hiring", "new_listing", "new_domain", "site_changed", "new_company", "ads"})


def record(conn, workspace_id: int, business_id: int, kind: str, source: str, *, key: str, summary: str,
           observed_at: datetime | None = None, evidence_url: str | None = None, data: dict[str, Any] | None = None) -> None:
    """Insert or refresh one piece of evidence (unique per business, kind, source and key)."""
    conn.execute(
        """INSERT INTO business_signals (workspace_id, business_id, kind, source, evidence_key, observed_at, detected_at,
                                         evidence_url, summary, data)
           VALUES (%s, %s, %s, %s, %s, %s, now(), %s, %s, %s)
           ON CONFLICT (business_id, kind, source, evidence_key) DO UPDATE
              -- the first date seen for a piece of evidence wins: sites that print "today" as the posting
              -- date on every page view must not look new forever (LEAST ignores NULLs)
              SET observed_at = LEAST(business_signals.observed_at, EXCLUDED.observed_at), evidence_url = EXCLUDED.evidence_url,
                  summary = EXCLUDED.summary, data = EXCLUDED.data""",
        (workspace_id, business_id, kind, source, key[:191], observed_at, evidence_url, summary[:255], json.dumps(data or {})),
    )


def for_business(conn, business_id: int) -> list[dict[str, Any]]:
    """Newest first (undated last)."""
    return conn.execute(
        """SELECT kind, source, observed_at, detected_at, evidence_url, summary, data FROM business_signals
            WHERE business_id = %s ORDER BY observed_at DESC NULLS LAST, id DESC""", (business_id,)).fetchall()


def replace_hiring(conn, workspace_id: int, business_id: int, found: list[dict]) -> None:
    """Record this crawl's hiring evidence and drop site/ATS hiring rows it no longer shows (filled post,
    emptied board, careers page that stopped saying it is hiring)."""
    for s in found:
        record(conn, workspace_id, business_id, "hiring", s["source"], key=s["key"], summary=s["summary"],
               observed_at=s["observed_at"], evidence_url=s["evidence_url"], data=s["data"])
    keep = [s['source'] + chr(31) + s['key'][:191] for s in found]
    conn.execute(
        """DELETE FROM business_signals WHERE business_id = %s AND kind = 'hiring'
              AND (source = 'site' OR source LIKE 'ats:%%') AND NOT (source || chr(31) || evidence_key = ANY(%s))""",
        (business_id, keep),
    )


DECAY_WINDOW_DAYS = 130  # Timing steps down at 14, 45 and 120 days; rescore while a signal is inside that


def queue_decay(conn) -> int:
    """Once a day per workspace: rescore leads with a recent buying signal, so Timing steps down as the
    signal ages even when nothing else touches the lead. Returns how many jobs were queued."""
    rows = conn.execute(
        """INSERT INTO worker_jobs (workspace_id, type, payload, priority, idempotency_key, created_at, updated_at)
           SELECT DISTINCT workspace_id, 'signals.decay', '{}'::jsonb, 220,
                  'signals.decay:' || workspace_id || ':' || to_char(now(), 'YYYY-MM-DD'), now(), now()
             FROM business_signals WHERE observed_at > now() - make_interval(days => %s)
           ON CONFLICT (idempotency_key) DO NOTHING RETURNING id""",
        (DECAY_WINDOW_DAYS,),
    ).fetchall()
    return len(rows)
