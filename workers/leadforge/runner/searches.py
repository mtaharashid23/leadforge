"""Search-level bookkeeping shared by all handlers: params, progress, completion (spec §23.6)."""

from __future__ import annotations

import json
from typing import Any

import psycopg

from leadforge import signals
from leadforge.resolve import normalize
from leadforge.scoring import learn
from leadforge.scoring.score import MODEL_VERSION, TIERS, score
from leadforge.verify import phone

DISCOVERY_TYPES = ("search.orchestrate", "maps.cell", "osm.area", "fsq.area", "cc.area", "cc.site")
ENRICH_TYPES = ("enrich.site", "enrich.verify", "registry.lookup")


def load(conn: psycopg.Connection, search_id: int, workspace_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM searches WHERE id = %s AND workspace_id = %s", (search_id, workspace_id)).fetchone()
    if row is None:
        raise LookupError(f"search {search_id} not found in workspace {workspace_id}")
    return row


def refresh_progress(conn: psycopg.Connection, search_id: int) -> None:
    """Recompute the persisted progress snapshot the dashboard streams over SSE."""
    stats = conn.execute(
        """SELECT
             count(*) AS total,
             count(*) FILTER (WHERE status IN ('done','dead','failed')) AS done,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = ANY(%(disc)s)) AS discovering,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = ANY(%(disc)s) AND type <> 'osm.area') AS discovering_not_osm,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = ANY(%(enr)s)) AS enriching,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = 'registry.lookup') AS registry,
             count(*) FILTER (WHERE status IN ('queued','running') AND type = ANY(%(post)s || ARRAY['coverage.boost'])) AS deduping
           FROM worker_jobs WHERE search_id = %(id)s""",
        {"id": search_id, "disc": list(DISCOVERY_TYPES), "enr": list(ENRICH_TYPES), "post": list(POST_STAGES)},
    ).fetchone()
    leads = conn.execute(
        """SELECT count(*) AS found,
                  count(*) FILTER (WHERE b.enrich_status IN ('done','failed','skipped')) AS enriched,
                  count(*) FILTER (WHERE b.website IS NOT NULL) AS websites,
                  count(*) FILTER (WHERE b.website IS NOT NULL AND b.enrich_status IN ('done','failed')) AS sites_checked,
                  count(*) FILTER (WHERE b.email IS NOT NULL) AS with_email
             FROM search_business sb JOIN businesses b ON b.id = sb.business_id
            WHERE sb.search_id = %s""",
        (search_id,),
    ).fetchone()
    blocked = conn.execute("SELECT count(*) AS n FROM grid_cells WHERE search_id = %s AND status = 'blocked'", (search_id,)).fetchone()["n"]
    stage = ("discovering" if stats["discovering"] else "enriching" if stats["enriching"]
             else "deduping" if stats["deduping"] else "done")
    # Outside our own Overpass regions OSM runs last on slow public servers; say so instead of "searching".
    only_osm = stats["discovering"] and not stats["discovering_not_osm"] and not stats["enriching"]
    message = {
        "discovering": (f"Asking OpenStreetMap (public servers, can be slow) · {leads['found']} businesses found"
                        if only_osm else f"Searching sources · {leads['found']} businesses so far"),
        "enriching": (f"Checking Companies House · {stats['registry']} left" if stats["enriching"] == stats["registry"]
                      else f"Checking websites · {leads['sites_checked']}/{leads['websites']}"),
        "deduping": f"Finishing up · merging duplicates and measuring coverage for {leads['found']} businesses",
        "done": f"{leads['found']} businesses · {leads['with_email']} with email",
    }[stage]
    if blocked:
        message += f" · Google paused {blocked} area(s), backing off"
    progress = {
        "done": stats["done"], "total": stats["total"], "message": message, "stage": stage,
        "found": leads["found"], "enriched": leads["enriched"], "websites": leads["websites"], "sites_checked": leads["sites_checked"],
        "with_email": leads["with_email"], "blocked_cells": blocked,
    }
    conn.execute(
        """UPDATE searches SET progress = COALESCE(progress, '{}'::jsonb) || %s::jsonb, status = CASE WHEN status = 'queued' THEN 'running' ELSE status END,
                  started_at = COALESCE(started_at, now()), updated_at = now()
            WHERE id = %s AND type = 'leads' AND status IN ('queued', 'running')""",
        (json.dumps(progress), search_id),
    )


# Steps that run once per search after discovery + enrichment have settled, in this order.
POST_STAGES = ("ai.fit", "resolve.fuzzy", "coverage.compute")
# Round 0 ends with one coverage boost; if it queued more Maps cells, round 1 repeats the stages above.
BOOST_STAGE = "coverage.boost"
PRIORITY_POST = 200


def maybe_finish(conn: psycopg.Connection, search_id: int) -> bool:
    """Once no job for a leads search is queued or running: start the next post-stage (dedupe, …)
    that has not run yet, or mark the search done. Call after the job's own completion is
    committed, so the last finisher always sees every other job settled."""
    with conn.transaction():
        s = conn.execute("SELECT id, workspace_id, status, progress FROM searches WHERE id = %s AND type = 'leads' FOR UPDATE",
                         (search_id,)).fetchone()
        if s is None or s["status"] not in ("queued", "running"):
            return False
        if conn.execute("SELECT 1 FROM worker_jobs WHERE search_id = %s AND status IN ('queued', 'running') LIMIT 1",
                        (search_id,)).fetchone():
            return False
        rnd = int((s["progress"] or {}).get("boost_round", 0))
        stages = POST_STAGES + ((BOOST_STAGE,) if rnd == 0 else ())
        for stage in stages:
            done = conn.execute(
                """SELECT 1 FROM worker_jobs WHERE search_id = %s AND type = %s
                      AND COALESCE((payload->>'round')::int, 0) = %s LIMIT 1""", (search_id, stage, rnd)).fetchone()
            if done is None:
                key = f"{stage}:{search_id}" if rnd == 0 else f"{stage}:{search_id}:r{rnd}"
                conn.execute(
                    """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, priority, idempotency_key, created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, now(), now()) ON CONFLICT (idempotency_key) DO NOTHING""",
                    (s["workspace_id"], search_id, stage, json.dumps({"search_id": search_id, "round": rnd}), PRIORITY_POST, key),
                )
                return False
        conn.execute(
            """UPDATE searches SET status = 'done', finished_at = now(), updated_at = now(),
                      progress = progress || jsonb_build_object('stage', 'done', 'new_count',
                          (SELECT count(*) FROM search_business WHERE search_id = %(id)s AND is_new))
                WHERE id = %(id)s""",
            {"id": search_id},
        )
        return True


def phone_sources(conn: psycopg.Connection, business_id: int, e164: str, region: str | None) -> set[str]:
    """Every independent source that published this exact number: source records + own website."""
    found: set[str] = set()
    for r in conn.execute(
        """SELECT sr.source, sr.payload->>'phone_raw' AS raw FROM business_sources bs
             JOIN source_records sr ON sr.id = bs.source_record_id WHERE bs.business_id = %s""", (business_id,)):
        if r["raw"] and normalize.phone_e164(r["raw"], region) == e164:
            found.add(r["source"])
    row = conn.execute("SELECT seen_in FROM business_contacts WHERE business_id = %s AND kind = 'phone' AND value = %s",
                       (business_id, e164)).fetchone()
    if row:
        found |= set(row["seen_in"] or [])
    return found


def rescore(conn: psycopg.Connection, business_id: int, keywords_or_params, region: str | None = None) -> int:
    """Recompute phone verdict + score. Pass the search params (keywords, country, profile) or, for older
    callers, a keyword list."""
    from leadforge import profiles

    params = keywords_or_params if isinstance(keywords_or_params, dict) else {"keywords": list(keywords_or_params)}
    region = region or params.get("country")
    keywords = profiles.all_terms(params) if params.get("keywords") is not None else []
    biz = conn.execute("SELECT * FROM businesses WHERE id = %s", (business_id,)).fetchone()
    contacts = conn.execute("SELECT kind, value, verdict, origin FROM business_contacts WHERE business_id = %s", (business_id,)).fetchall()
    phone_verdict = None
    if biz["phone_e164"]:
        wa = any(c["kind"] == "whatsapp" and c["value"] == biz["phone_e164"] for c in contacts)
        phone_verdict = phone.verdict(biz["phone_e164"], phone_sources(conn, business_id, biz["phone_e164"], region),
                                      whatsapp_published=wa)
        conn.execute("""UPDATE business_contacts SET verdict = %s, verified_at = now()
                         WHERE business_id = %s AND kind = 'phone' AND value = %s AND verdict IS DISTINCT FROM %s""",
                     (phone_verdict, business_id, biz["phone_e164"], phone_verdict))
    biz = {**biz, "phone_verdict": phone_verdict}
    result = score(biz, contacts, keywords, need_signals=profiles.need_signals(params),
                   exclusion=profiles.excluded(biz.get("name"), biz.get("categories"), params),
                   signals=signals.for_business(conn, business_id))
    learned = None
    model = learn.model_for(conn, biz["workspace_id"], profiles.profile(params).get("id"))
    if model:
        adj, top = learn.adjustment(learn.features(biz, learn.business_sources(conn, business_id)), model["weights"])
        learned = {"adjustment": adj, "top": [[f, w] for f, w in top], "labels": model["labels"], "scope": model["scope"]}
        result.total = int(max(0, min(100, round(result.total + adj))))
        result.tier = next((name for floor, name in TIERS if result.total >= floor), "low")
    conn.execute(
        """UPDATE businesses SET score = %s, score_breakdown = %s, score_confidence = %s, tier = %s, phone_verdict = %s,
                  updated_at = now() WHERE id = %s""",
        (result.total, json.dumps({"dims": result.parts, "reasons": result.reasons, "measured": result.measured,
                     "provisional": result.provisional, "model": MODEL_VERSION, "learned": learned}),
         result.confidence, result.tier, phone_verdict, business_id),
    )
    return result.total
