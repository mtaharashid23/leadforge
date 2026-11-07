"""Buying signals (spec §10 Timing, Phase 4): dated, evidence-linked facts such as a job post, a newly
created listing or a changed website. Producers call `record()`; scoring reads `for_business()`."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

# Kinds that say "now is a good time"; the others (reviews, closed) feed other dimensions.
# Kinds that fill the score's Timing. new_domain is shown as evidence only: at the Phase 4 gate 15 of 18 were
# true (83 %, below the 90 % bar), the misses being lapsed domains, mockups and aggregators that copy the name.
TIMING_KINDS = frozenset({"hiring", "new_listing", "site_changed", "new_company", "ads"})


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


NEW_WITHIN_DAYS = 365  # a listing or domain younger than this counts as "newly opened" / "new website"
_START = re.compile(r"^~?\s*(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


def _recent(when: datetime | None, now: datetime) -> bool:
    return when is not None and timedelta(0) <= now - when <= timedelta(days=NEW_WITHIN_DAYS)


def from_listing(conn, workspace_id: int, business_id: int, rec, now: datetime | None = None) -> None:
    """Listing/opening dates a source publishes: Foursquare date_created, OSM start_date/opening_date."""
    now = now or datetime.now(timezone.utc)
    extra = rec.extra or {}
    if rec.source == "fsq" and extra.get("date_created"):
        try:
            when = datetime.fromisoformat(str(extra["date_created"])[:10]).replace(tzinfo=timezone.utc)
        except ValueError:
            return
        if _recent(when, now):
            record(conn, workspace_id, business_id, "new_listing", "fsq", key=f"fsq:{rec.source_id}",
                   summary=f"Listed on Foursquare in {when.strftime('%B %Y')}", observed_at=when,
                   evidence_url=f"https://foursquare.com/v/{rec.source_id}")
    elif rec.source == "osm" and (m := _START.match(str(extra.get("start_date") or ""))):
        year, month, day = int(m.group(1)), m.group(2), m.group(3)
        url = f"https://www.openstreetmap.org/{rec.source_id}"
        if month:
            try:
                when = datetime(year, int(month), int(day or 1), tzinfo=timezone.utc)
            except ValueError:
                return
            if _recent(when, now):
                record(conn, workspace_id, business_id, "new_listing", "osm", key=f"osm:{rec.source_id}",
                       summary=f"Opened {when.strftime('%B %Y')} (OpenStreetMap)", observed_at=when, evidence_url=url)
        elif year >= now.year - 1:  # a year alone is too vague to date: evidence only
            record(conn, workspace_id, business_id, "new_listing", "osm", key=f"osm:{rec.source_id}",
                   summary=f"Opened in {year} (OpenStreetMap)", observed_at=None, evidence_url=url)


def from_rerun(conn, workspace_id: int, business_id: int, search: dict) -> None:
    """A scheduled re-run found a business this workspace never saw before (not on the first run, where
    everything is new)."""
    saved = search.get("saved_search_id")
    if not saved:
        return
    earlier = conn.execute("SELECT 1 FROM searches WHERE saved_search_id = %s AND id < %s LIMIT 1", (saved, search["id"])).fetchone()
    new = conn.execute("SELECT is_new FROM search_business WHERE search_id = %s AND business_id = %s", (search["id"], business_id)).fetchone()
    if earlier and new and new["is_new"]:
        record(conn, workspace_id, business_id, "new_listing", "rerun", key=f"rerun:{saved}",
               summary="New since your last scheduled run", observed_at=datetime.now(timezone.utc))


def from_domain(conn, workspace_id: int, business_id: int, domain: str | None) -> None:
    from leadforge.enrich import rdap

    when = rdap.registered_at(conn, domain or "")
    if _recent(when, datetime.now(timezone.utc)):
        record(conn, workspace_id, business_id, "new_domain", "rdap", key=domain.lower(),
               summary=f"Website domain {domain.lower()} registered {when.strftime('%B %Y')}", observed_at=when,
               evidence_url=f"https://lookup.icann.org/en/lookup?name={domain.lower()}")


def from_registration(conn, workspace_id: int, business_id: int, found, now: datetime | None = None) -> bool:
    """`new_company` when the registry shows the lead's company was incorporated within NEW_WITHIN_DAYS.
    Returns True when a signal was recorded."""
    try:
        d = datetime.fromisoformat(str(found.incorporated_on)).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    if not _recent(d, now or datetime.now(timezone.utc)):
        return False
    record(conn, workspace_id, business_id, "new_company", "companies_house", key=str(found.company_number),
           summary=f"{found.legal_name or 'Company'} incorporated {d.day} {d:%B %Y} (Companies House {found.company_number})",
           observed_at=d, evidence_url=found.source_url, data={"company_status": found.company_status})
    return True


def replace_site_reviews(conn, workspace_id: int, business_id: int, found: dict | None) -> None:
    """One 'reviews' row per business from its own website's structured data (gone when the site drops it)."""
    # Replaced, not upserted: here the date is "newest review", which must move forward (record() keeps the first).
    conn.execute("DELETE FROM business_signals WHERE business_id = %s AND kind = 'reviews' AND source = 'site'", (business_id,))
    if found is None:
        return
    record(conn, workspace_id, business_id, "reviews", "site", key="site", summary=found["summary"],
           observed_at=found["newest"], evidence_url=found["evidence_url"],
           data={"rating": found["rating"], "count": found["count"]})
