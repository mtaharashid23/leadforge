"""Entity resolution pass 1 (exact keys) + survivorship (spec §9).

Match order inside one workspace: source id (Google data id / OSM id) → registrable domain →
E.164 phone. Fuzzy name+distance matching lives in resolve/fuzzy.py. Every field we set records
{source, at} in businesses.provenance.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone

import psycopg
from psycopg import errors

from leadforge.common.models import SourceRecord
from leadforge.resolve import normalize

# Higher wins when two sources disagree on a field.
PRIORITY = {"google_maps": 2, "osm": 1, "fsq": 1, "website": 0}
FIELDS = ("name", "primary_category", "address", "lat", "lng", "phone_e164", "website", "domain", "email", "rating", "review_count")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_id(rec: SourceRecord) -> str:
    return "b_" + hashlib.sha256(f"{rec.source}:{rec.source_id}".encode()).hexdigest()[:14]


def _values(rec: SourceRecord, region: str | None) -> dict:
    platform = normalize.platform_contact(rec.website, region)
    return {
        "name": rec.name.strip() or None,
        "primary_category": rec.categories[0] if rec.categories else None,
        "address": rec.address,
        "lat": rec.lat,
        "lng": rec.lng,
        "phone_e164": normalize.phone_e164(rec.phone_raw, region),
        "website": None if platform else rec.website,
        "domain": None if platform else normalize.domain(rec.website),
        "_platform": platform,
        "email": (rec.email or "").strip().lower() or None,
        "rating": rec.rating,
        "review_count": rec.review_count,
    }


def suppression_hash(value: str) -> str:
    """Same normalisation as the PHP Suppression::hash: lower(trim()) then SHA-256."""
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def is_suppressed(conn: psycopg.Connection, workspace_id: int, pairs: list[tuple[str, str | None]]) -> bool:
    pairs = [(k, suppression_hash(v)) for k, v in pairs if v]
    if not pairs:
        return False
    row = conn.execute(
        "SELECT 1 FROM suppression_entries WHERE workspace_id = %s AND (kind, value_hash) IN ("
        + ", ".join(["(%s, %s)"] * len(pairs)) + ") LIMIT 1",
        (workspace_id, *[x for pair in pairs for x in pair]),
    ).fetchone()
    return row is not None


def _lock_keys(conn: psycopg.Connection, workspace_id: int, rec: SourceRecord, vals: dict) -> None:
    """Serialise merges that could match each other (same source id, domain or phone), so two
    workers cannot both miss and both insert. Sorted to avoid lock-order deadlocks."""
    keys = sorted(filter(None, [
        f"{workspace_id}:src:{rec.source}:{rec.source_id}",
        vals["domain"] and f"{workspace_id}:domain:{vals['domain']}",
        vals["phone_e164"] and f"{workspace_id}:phone:{vals['phone_e164']}",
    ]))
    for key in keys:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))


def _find(conn: psycopg.Connection, workspace_id: int, rec: SourceRecord, vals: dict) -> dict | None:
    # A domain/phone match must not swallow a listing the same source already knows is different
    # (e.g. two branches of a chain sharing one website).
    strong_col = {"google_maps": "google_data_id", "osm": "osm_id", "fsq": "fsq_id"}.get(rec.source)
    guard = f" AND ({strong_col} IS NULL OR {strong_col} = %s)" if strong_col else ""
    if strong_col:  # a listing merged away by fuzzy dedupe resolves to the business that absorbed it
        row = conn.execute(
            """SELECT b.* FROM business_aliases a JOIN businesses b ON b.id = a.business_id
                WHERE a.workspace_id = %s AND a.source = %s AND a.source_id = %s FOR UPDATE OF b""",
            (workspace_id, rec.source, rec.source_id),
        ).fetchone()
        if row:
            return row
    probes: list[tuple[str, object]] = []
    if rec.source == "google_maps":
        probes.append(("google_data_id", rec.source_id))
    elif rec.source == "osm":
        probes.append(("osm_id", rec.source_id))
    elif rec.source == "fsq":
        probes.append(("fsq_id", rec.source_id))
    if vals["domain"]:
        probes.append(("domain", vals["domain"]))
    if vals["phone_e164"]:
        probes.append(("phone_e164", vals["phone_e164"]))
    for column, value in probes:
        weak = column in ("domain", "phone_e164")
        row = conn.execute(
            f"SELECT * FROM businesses WHERE workspace_id = %s AND {column} = %s{guard if weak else ''} ORDER BY id LIMIT 1 FOR UPDATE",
            (workspace_id, value, rec.source_id) if (weak and guard) else (workspace_id, value),
        ).fetchone()
        if row:
            return row
    return None


def _store_source(conn: psycopg.Connection, rec: SourceRecord) -> int:
    payload = asdict(rec)
    payload.pop("raw", None)
    return conn.execute(
        """INSERT INTO source_records (source, source_id, payload, parser_version, fetched_at)
           VALUES (%s, %s, %s, %s, now())
           ON CONFLICT (source, source_id) DO UPDATE
              SET payload = EXCLUDED.payload, parser_version = EXCLUDED.parser_version, fetched_at = now()
           RETURNING id""",
        (rec.source, rec.source_id, json.dumps(payload, default=str), rec.extra.get("parser_version")),
    ).fetchone()["id"]


def _merge_fields(existing: dict, vals: dict, source: str) -> tuple[dict, dict]:
    """Return (changed column values, updated provenance)."""
    prov = dict(existing.get("provenance") or {})
    changes: dict = {}
    for field in FIELDS:
        new = vals.get(field)
        if new in (None, ""):
            continue
        current = existing.get(field)
        current_src = (prov.get(field) or {}).get("source")
        if current in (None, "") or PRIORITY.get(source, 0) > PRIORITY.get(current_src, -1):
            if current != new:
                changes[field] = new
            prov[field] = {"source": source, "at": _now()}
    return changes, prov


def _add_contact(conn: psycopg.Connection, business_id: int, kind: str, value: str | None, source: str,
                 label: str | None = None, source_url: str | None = None, origin: str = "published") -> None:
    if not value:
        return
    conn.execute(
        """INSERT INTO business_contacts AS bc (business_id, kind, value, label, source, source_url, origin, seen_in, checked_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, jsonb_build_array(%s::text), now())
           ON CONFLICT (business_id, kind, value) DO UPDATE SET checked_at = now(),
               origin = CASE WHEN EXCLUDED.origin = 'published' THEN 'published' ELSE bc.origin END,
               seen_in = CASE WHEN bc.seen_in ? EXCLUDED.source THEN bc.seen_in ELSE bc.seen_in || jsonb_build_array(EXCLUDED.source) END""",
        (business_id, kind, value[:255], label, source, source_url, origin, source),
    )


def upsert_business(conn: psycopg.Connection, workspace_id: int, search_id: int, rec: SourceRecord,
                    region: str | None) -> tuple[int | None, bool]:
    """Merge one source record into the workspace's businesses. Returns (business_id, created);
    business_id is None when the record matches the workspace's suppression list."""
    for attempt in range(3):
        try:
            with conn.transaction():
                return _upsert(conn, workspace_id, search_id, rec, region)
        except errors.UniqueViolation:
            if attempt == 2:
                raise  # a concurrent worker inserted the same business; retry finds it
    raise RuntimeError("unreachable")


def _upsert(conn, workspace_id, search_id, rec, region) -> tuple[int | None, bool]:
    vals = _values(rec, region)
    if is_suppressed(conn, workspace_id, [("domain", vals["domain"]), ("email", vals["email"]), ("phone", vals["phone_e164"]),
                                          ("source", f"{rec.source}:{rec.source_id}")]):
        return None, False
    _lock_keys(conn, workspace_id, rec, vals)
    source_record_id = _store_source(conn, rec)
    existing = _find(conn, workspace_id, rec, vals)
    if existing is not None and existing["status"] == "suppressed":
        return None, False
    categories = [c for c in rec.categories if c]

    if existing is None:
        prov = {f: {"source": rec.source, "at": _now()} for f in FIELDS if vals.get(f) not in (None, "")}
        row = conn.execute(
            """INSERT INTO businesses (workspace_id, stable_id, name, name_norm, primary_category, categories, address,
                   lat, lng, geog, phone_e164, website, domain, email, rating, review_count,
                   google_data_id, google_place_id, osm_id, fsq_id, provenance, first_seen_at, last_seen_at, created_at, updated_at)
               VALUES (%(ws)s, %(sid)s, %(name)s, %(norm)s, %(primary_category)s, %(cats)s, %(address)s, %(lat)s, %(lng)s,
                   CASE WHEN %(lat)s::float8 IS NULL THEN NULL ELSE ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326)::geography END,
                   %(phone_e164)s, %(website)s, %(domain)s, %(email)s, %(rating)s, %(review_count)s,
                   %(gid)s, %(pid)s, %(osm)s, %(fsq)s, %(prov)s, now(), now(), now(), now())
               RETURNING id""",
            {**vals, "ws": workspace_id, "sid": _stable_id(rec), "norm": normalize.name_norm(rec.name),
             "cats": json.dumps(categories), "prov": json.dumps(prov),
             "gid": rec.source_id if rec.source == "google_maps" else None,
             "pid": rec.extra.get("place_id") if rec.source == "google_maps" else None,
             "osm": rec.source_id if rec.source == "osm" else None,
             "fsq": rec.source_id if rec.source == "fsq" else None},
        ).fetchone()
        business_id, created = row["id"], True
    else:
        business_id, created = existing["id"], False
        changes, prov = _merge_fields(existing, vals, rec.source)
        merged_cats = list(dict.fromkeys([*(existing.get("categories") or []), *categories]))
        sets = {**changes, "provenance": json.dumps(prov), "categories": json.dumps(merged_cats)}
        if "name" in changes:
            sets["name_norm"] = normalize.name_norm(changes["name"])
        if rec.source == "google_maps" and not existing.get("google_data_id"):
            sets["google_data_id"] = rec.source_id
            sets["google_place_id"] = rec.extra.get("place_id")
        if rec.source == "osm" and not existing.get("osm_id"):
            sets["osm_id"] = rec.source_id
        if rec.source == "fsq" and not existing.get("fsq_id"):
            sets["fsq_id"] = rec.source_id
        assignments = ", ".join(f"{k} = %({k})s" for k in sets)
        geog = ", geog = ST_SetSRID(ST_MakePoint(lng, lat), 4326)::geography" if ("lat" in changes or "lng" in changes) else ""
        conn.execute(
            f"UPDATE businesses SET {assignments}, last_seen_at = now(), updated_at = now() WHERE id = %(id)s",
            {**sets, "id": business_id},
        )
        if geog:
            conn.execute(f"UPDATE businesses SET {geog.lstrip(', ')} WHERE id = %s AND lat IS NOT NULL", (business_id,))

    # is_new: first time this workspace ever saw the business, so scheduled re-runs can show only new ones.
    conn.execute("INSERT INTO search_business (search_id, business_id, is_new) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                 (search_id, business_id, created))
    conn.execute("INSERT INTO business_sources (business_id, source_record_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                 (business_id, source_record_id))
    _add_contact(conn, business_id, "phone", vals["phone_e164"], rec.source)
    _add_contact(conn, business_id, "email", vals["email"], rec.source)
    _add_contact(conn, business_id, "website", vals["website"], rec.source)
    if vals["_platform"]:
        kind, label, value = vals["_platform"]
        _add_contact(conn, business_id, kind, value, rec.source, label=label)
    if vals["website"] is None:
        conn.execute("""UPDATE businesses SET enrich_status = 'skipped', enrich_note = 'no website'
                         WHERE id = %s AND enrich_status = 'pending' AND website IS NULL""", (business_id,))
    return business_id, created


def add_contact(conn: psycopg.Connection, business_id: int, kind: str, value: str | None, source: str,
                label: str | None = None, source_url: str | None = None, origin: str = "published") -> None:
    _add_contact(conn, business_id, kind, value, source, label, source_url, origin)
