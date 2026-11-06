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
              SET observed_at = EXCLUDED.observed_at, evidence_url = EXCLUDED.evidence_url,
                  summary = EXCLUDED.summary, data = EXCLUDED.data""",
        (workspace_id, business_id, kind, source, key[:191], observed_at, evidence_url, summary[:255], json.dumps(data or {})),
    )


def for_business(conn, business_id: int) -> list[dict[str, Any]]:
    """Newest first (undated last)."""
    return conn.execute(
        """SELECT kind, source, observed_at, detected_at, evidence_url, summary, data FROM business_signals
            WHERE business_id = %s ORDER BY observed_at DESC NULLS LAST, id DESC""", (business_id,)).fetchall()
