"""Fuzzy dedupe (spec §9 step 4): find pairs the exact resolver missed — same place, similar name —
auto-merge the near-certain ones and queue the rest for a human. Every merge stores a full
snapshot in `merge_log`, so it can be undone exactly.

Score (Phase 2 ruling): 0.45·name + 0.25·distance + 0.15·address + 0.15·shared phone/domain, with
name compared on its distinctive words ("Dr. Ali Dental Clinic" → "ali"). Two records that carry
different ids from the same source (two Google listings) are never auto-merged.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass

import psycopg

from leadforge.resolve.merge import FIELDS

MAX_DISTANCE_M = 150
AUTO_MERGE_AT = 0.85
REVIEW_AT = 0.65
SELF_DUPLICATING = frozenset({"osm", "fsq"})
SAME_SOURCE_AUTO_AT = 0.95
STRONG_IDS = (("google_maps", "google_data_id"), ("osm", "osm_id"), ("fsq", "fsq_id"))
ID_COLUMNS = ("google_data_id", "google_place_id", "osm_id", "fsq_id")
FILL_COLUMNS = (*FIELDS, "primary_category", "tech", "site_audit")

# Words that say what a business is, not which one it is, per language. Place names are not listed:
# each run learns them from its own addresses (see `area_words`), which works in every country.
GENERIC_WORDS = {
    "en": """the and of & a an at by in on pvt private ltd limited co company llc inc corp plc group
        dr doctor drs prof professor dentist dentists dental dentistry clinic clinics hospital medical centre center care
        health surgery surgeon orthodontic orthodontics aesthetic aesthetics cosmetic skin laser diagnostic lab laboratory
        pharmacy chemist chemists drugstore restaurant restaurants cafe coffee bakery bakers sweets food foods kitchen grill
        bbq hotel inn resort salon saloon parlour parlor beauty spa barber barbers hair hairdresser unisex men mens women
        ladies gents grooming lounge signature bridal makeover nails gym fitness club studio academy school college institute
        store shop shops mart market supermarket traders trading enterprises services service solutions agency office
        branch main new old official best top international""",
    "ur": """dukan dukaan markaz shifa hakeem dawakhana tibbi matab sweets mithai karyana general store bhai sons
        brothers enterprises traders""",
    "ar": """al el مطعم مقهى كافيه صالون حلاقة عيادة عيادات مستشفى مركز صيدلية مخبز فندق شركة مؤسسة متجر محل سوق
        طبيب اسنان أسنان تجميل نادي رياضي مكتب مجموعة فرع matam mataam maqha salon iyada markaz saydaliya sharika""",
    "ur_script": """دکان کلینک ہسپتال میڈیکل سنٹر سینٹر فارمیسی ریسٹورنٹ ہوٹل بیوٹی پارلر سیلون جم اسکول اکیڈمی""",
    "fr": """le la les de du des et cabinet clinique centre pharmacie boulangerie patisserie restaurant brasserie salon
        coiffure coiffeur institut beaute dentaire dentiste docteur medecin sarl sas eurl""",
    "de": """der die das und gmbh ag kg ohg praxis zahnarzt zahnarztpraxis zahnaerzte arzt apotheke backerei baeckerei
        bäckerei friseur friseursalon kosmetik restaurant gaststatte gasthaus cafe hotel studio zentrum""",
    "es": """el la los las de del y sa sl clinica centro farmacia panaderia restaurante cafeteria peluqueria salon belleza
        dental dentista doctor medico gimnasio hotel tienda""",
    "tr": """ve ltd sti as klinik merkezi merkez eczane eczanesi firin restoran lokanta kafe kuafor guzellik salonu dis
        hekimi otel spor""",
}


def _ascii(text: str) -> str:
    """Latin form of any script (Arabic, Urdu, Cyrillic, Chinese, accents...) so names written in two
    scripts can still be compared. anyascii is ISC-licensed."""
    from anyascii import anyascii

    return anyascii(text)


GENERIC = frozenset(w for words in GENERIC_WORDS.values() for raw in words.split()
                    for w in re.sub(r"[^\w\s&]", " ", _ascii(unicodedata.normalize("NFKC", raw)).lower()).split()
                    if len(w) > 1 or w == "&")  # single letters left over from transliteration would cut real names
AREA_WORD_SHARE = 0.25  # an address token in >= 25 % of a search's addresses is a place name there
AREA_WORD_MIN = 3


@dataclass
class RunResult:
    pairs: int = 0
    auto_merged: int = 0
    queued: int = 0


# --- similarity ---------------------------------------------------------------------------------

def _norm(text: str | None) -> str:
    s = _ascii(unicodedata.normalize("NFKC", text or "")).lower()
    s = re.sub(r"['’`\-_.]", " ", s)
    s = re.sub(r"[^\w\s&]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _trigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for word in text.split():
        padded = f"  {word} "
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return grams


def similarity(a: str | None, b: str | None) -> float:
    """pg_trgm-style word trigram similarity: |A∩B| / |A∪B|."""
    ta, tb = _trigrams(_norm(a)), _trigrams(_norm(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def core_name(name: str | None, extra: frozenset[str] = frozenset()) -> str:
    words = [w for w in _norm(name).split() if w not in GENERIC and w not in extra]
    return " ".join(words) if words else _norm(name)


def area_words(addresses: list[str | None], place_label: str | None = None) -> frozenset[str]:
    """Place-name tokens for one search: words that appear in a large share of its addresses ("Karachi",
    "DHA", "Dubai Marina") plus the area label the user picked. Learned per run, so it works anywhere."""
    docs = [set(_norm(a).split()) for a in addresses if a]
    counts: dict[str, int] = {}
    for d in docs:
        for w in d:
            counts[w] = counts.get(w, 0) + 1
    need = max(AREA_WORD_MIN, AREA_WORD_SHARE * len(docs))
    found = {w for w, n in counts.items() if n >= need and len(w) >= 2 and not w.isdigit()}
    return frozenset(found | set(_norm(place_label).split()))


def _non_latin(text: str | None) -> bool:
    return any(ch.isalpha() and ord(ch) > 0x024F for ch in text or "")


def _skeleton(core: str) -> str:
    """Consonant outline for names transliterated from scripts that omit vowels (Arabic, Urdu):
    "albyk" (البيك) -> "bk", "baik" -> "bk". The Arabic article is dropped when glued on."""
    out = []
    for w in core.split():
        if len(w) > 4 and w[:2] in ("al", "el"):
            w = w[2:]
        elif len(w) > 3 and w[0] == "l" and w[1] not in "aeiouy":  # anyascii writes ال as a bare "l"
            w = w[1:]
        w = re.sub(r"[aeiouy]", "", w)
        w = re.sub(r"(.)\1+", r"\1", w)
        if w:
            out.append(w)
    return " ".join(out)


def name_similarity(a: str | None, b: str | None, extra: frozenset[str] = frozenset()) -> float:
    ca, cb = core_name(a, extra), core_name(b, extra)
    # "Chai Khana" vs "Chaikhana": transliterated names split words differently, so also compare without spaces.
    sim = max(similarity(ca, cb), similarity(ca.replace(" ", ""), cb.replace(" ", "")))
    wa, wb = set(ca.split()), set(cb.split())
    small = wa if len(wa) <= len(wb) else wb
    # "Aylanto" vs "Aylanto Gulberg": one name contains the other's distinctive words. Capped at
    # 0.8 so containment alone can never reach the auto-merge threshold.
    if _non_latin(a) != _non_latin(b) or (_non_latin(a) and _non_latin(b)):
        sa, sb = _skeleton(ca), _skeleton(cb)
        if sa and sb:
            # Capped below the near-identical bonus: a script match alone never auto-merges.
            sim = max(sim, min(0.85, max(similarity(sa, sb), similarity(sa.replace(" ", ""), sb.replace(" ", "")))))
    if small and (wa <= wb or wb <= wa) and len("".join(small)) >= 4:
        # Two or more distinctive words fully inside the other name ("Hadiqa Kiani") is stronger evidence
        # than one, but stays under the 0.9 near-identical bonus so containment never auto-merges alone.
        sim = max(sim, 0.88 if len(small) >= 2 else 0.8)
    return round(sim, 3)


def score(*, name_sim: float, dist_m: float, addr_sim: float, same_contact: bool, addr_known: bool = True) -> float:
    """Weighted evidence. When either record has no address (common for OSM), the address weight is left
    out and the rest renormalised: a missing field is "unknown", not "different"."""
    dist_part = max(0.0, 1 - dist_m / MAX_DISTANCE_M)
    contact = 1.0 if same_contact else 0.0
    if addr_known:
        total = 0.45 * name_sim + 0.25 * dist_part + 0.15 * addr_sim + 0.15 * contact
    else:
        total = (0.45 * name_sim + 0.25 * dist_part + 0.15 * contact) / 0.85
    if name_sim >= 0.9 and dist_m <= 30:
        total = max(total, 0.95)
    return round(min(total, 1.0), 3)


# --- candidate generation ----------------------------------------------------------------------

def _pairs(conn: psycopg.Connection, workspace_id: int, search_id: int) -> list[dict]:
    return conn.execute(
        """SELECT LEAST(a.id, b.id) AS a_id, GREATEST(a.id, b.id) AS b_id,
                  ST_Distance(a.geog, b.geog) AS dist,
                  a.name AS a_name, b.name AS b_name, a.address AS a_addr, b.address AS b_addr,
                  a.phone_e164 AS a_phone, b.phone_e164 AS b_phone, a.domain AS a_domain, b.domain AS b_domain,
                  a.google_data_id AS a_google, b.google_data_id AS b_google, a.osm_id AS a_osm, b.osm_id AS b_osm,
                  a.fsq_id AS a_fsq, b.fsq_id AS b_fsq
             FROM businesses a
             JOIN search_business sb ON sb.business_id = a.id AND sb.search_id = %(search)s
             JOIN businesses b ON b.workspace_id = a.workspace_id AND b.id <> a.id AND b.geog IS NOT NULL
                              AND ST_DWithin(a.geog, b.geog, %(max)s)
            WHERE a.workspace_id = %(ws)s AND a.geog IS NOT NULL
              AND a.status <> 'suppressed' AND b.status <> 'suppressed'""",
        {"search": search_id, "ws": workspace_id, "max": MAX_DISTANCE_M},
    ).fetchall()


def _features(r: dict, extra: frozenset[str] = frozenset()) -> dict:
    same_phone = bool(r["a_phone"]) and r["a_phone"] == r["b_phone"]
    same_domain = bool(r["a_domain"]) and r["a_domain"] == r["b_domain"]
    conflict = None
    for src, key in (("google_maps", "google"), ("osm", "osm"), ("fsq", "fsq")):
        if r[f"a_{key}"] and r[f"b_{key}"] and r[f"a_{key}"] != r[f"b_{key}"]:
            conflict = src
            break
    if conflict is None and r["a_phone"] and r["b_phone"] and not same_phone and r["a_domain"] and r["b_domain"] and not same_domain:
        conflict = "contacts"  # both have a phone and a website, and neither matches: two businesses
    f = {
        "name_sim": name_similarity(r["a_name"], r["b_name"], extra),
        "dist_m": round(float(r["dist"]), 1),
        "addr_sim": round(similarity(r["a_addr"], r["b_addr"]), 3),
        "same_phone": same_phone, "same_domain": same_domain, "conflict": conflict,
        "a_name": r["a_name"], "b_name": r["b_name"],
    }
    f["addr_known"] = bool((r["a_addr"] or "").strip() and (r["b_addr"] or "").strip())
    f["score"] = score(name_sim=f["name_sim"], dist_m=f["dist_m"], addr_sim=f["addr_sim"], same_contact=same_phone or same_domain,
                       addr_known=f["addr_known"])
    return f


def run(conn: psycopg.Connection, workspace_id: int, search_id: int) -> RunResult:
    result = RunResult()
    seen: dict[tuple[int, int], dict] = {}
    for r in _pairs(conn, workspace_id, search_id):
        seen.setdefault((r["a_id"], r["b_id"]), r)
    search = conn.execute("SELECT params FROM searches WHERE id = %s", (search_id,)).fetchone()
    addresses = [r["address"] for r in conn.execute(
        "SELECT b.address FROM search_business sb JOIN businesses b ON b.id = sb.business_id WHERE sb.search_id = %s", (search_id,))]
    extra = area_words(addresses, ((search or {}).get("params") or {}).get("place_label"))
    scored = sorted(((k, _features(r, extra)) for k, r in seen.items()), key=lambda kv: -kv[1]["score"])
    result.pairs = len(scored)
    for (a_id, b_id), f in scored:
        if f["score"] < REVIEW_AT:
            # A pair that no longer scores high enough (matcher improved, data changed) leaves the queue.
            conn.execute(
                """UPDATE merge_candidates SET status = 'superseded', score = %s, features = %s, updated_at = now()
                    WHERE workspace_id = %s AND business_a_id = %s AND business_b_id = %s AND status = 'pending'""",
                (f["score"], json.dumps(f), workspace_id, a_id, b_id),
            )
            continue
        with conn.transaction():
            alive = conn.execute("SELECT count(*) AS n FROM businesses WHERE id IN (%s, %s)", (a_id, b_id)).fetchone()["n"]
            if alive < 2:
                continue  # one side was merged earlier in this run
            existing = conn.execute(
                "SELECT id, status FROM merge_candidates WHERE workspace_id = %s AND business_a_id = %s AND business_b_id = %s FOR UPDATE",
                (workspace_id, a_id, b_id),
            ).fetchone()
            if existing and existing["status"] not in ("pending",):
                continue  # rejected (or decided) by a human: never re-litigate automatically
            # Google keeps its own listings distinct, so two Google ids never auto-merge. OSM and Foursquare
            # often hold the same place twice (point + building, stale copy), so near-identical pairs may.
            auto = f["score"] >= AUTO_MERGE_AT and (
                f["conflict"] is None or (f["conflict"] in SELF_DUPLICATING and f["score"] >= SAME_SOURCE_AUTO_AT))
            if existing:
                cand_id = existing["id"]
                conn.execute("UPDATE merge_candidates SET score = %s, features = %s, updated_at = now() WHERE id = %s",
                             (f["score"], json.dumps(f), cand_id))
            else:
                cand_id = conn.execute(
                    """INSERT INTO merge_candidates (workspace_id, search_id, business_a_id, business_b_id, score, features,
                           status, created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, 'pending', now(), now()) RETURNING id""",
                    (workspace_id, search_id, a_id, b_id, f["score"], json.dumps(f)),
                ).fetchone()["id"]
            if auto:
                survivor, merged = _choose_survivor(conn, a_id, b_id)
                _merge(conn, workspace_id, survivor, merged, mode="auto", score=f["score"], candidate_id=cand_id,
                       search_id=search_id, user_id=None)
                conn.execute("UPDATE merge_candidates SET status = 'auto_merged', decided_at = now(), updated_at = now() WHERE id = %s",
                             (cand_id,))
                result.auto_merged += 1
            elif not existing:
                result.queued += 1
    return result


def _choose_survivor(conn: psycopg.Connection, a_id: int, b_id: int) -> tuple[int, int]:
    """Keep the richer record: Google listing first, then OSM, then the one with more fields, then the older."""
    rows = conn.execute(f"SELECT id, google_data_id, osm_id, {', '.join(FIELDS)} FROM businesses WHERE id IN (%s, %s)",
                        (a_id, b_id)).fetchall()

    def weight(r):
        return (bool(r["google_data_id"]), bool(r["osm_id"]), sum(r[f] not in (None, "") for f in FIELDS), -r["id"])

    best = max(rows, key=weight)
    other = next(r for r in rows if r["id"] != best["id"])
    return best["id"], other["id"]


# --- merge / unmerge ---------------------------------------------------------------------------

def _row(conn, sql: str, *args) -> dict | None:
    return conn.execute(sql, args).fetchone()


def _merge(conn: psycopg.Connection, ws: int, survivor_id: int, merged_id: int, *, mode: str, score: float | None,
           candidate_id: int | None, search_id: int | None, user_id: int | None) -> int:
    s = _row(conn, "SELECT to_jsonb(b) - 'geog' AS j FROM businesses b WHERE id = %s AND workspace_id = %s FOR UPDATE", survivor_id, ws)["j"]
    m = _row(conn, "SELECT to_jsonb(b) - 'geog' AS j FROM businesses b WHERE id = %s AND workspace_id = %s FOR UPDATE", merged_id, ws)["j"]
    snapshot = {
        "merged": m,
        "merged_contacts": [r["j"] for r in conn.execute("SELECT to_jsonb(c) AS j FROM business_contacts c WHERE business_id = %s", (merged_id,))],
        "survivor_contacts": [r["j"] for r in conn.execute("SELECT to_jsonb(c) AS j FROM business_contacts c WHERE business_id = %s", (survivor_id,))],
        "merged_sources": [r["source_record_id"] for r in conn.execute("SELECT source_record_id FROM business_sources WHERE business_id = %s", (merged_id,))],
        "survivor_sources": [r["source_record_id"] for r in conn.execute("SELECT source_record_id FROM business_sources WHERE business_id = %s", (survivor_id,))],
        "merged_searches": [r["search_id"] for r in conn.execute("SELECT search_id FROM search_business WHERE business_id = %s", (merged_id,))],
        "survivor_searches": [r["search_id"] for r in conn.execute("SELECT search_id FROM search_business WHERE business_id = %s", (survivor_id,))],
        "repointed_aliases": [r["id"] for r in conn.execute("SELECT id FROM business_aliases WHERE business_id = %s", (merged_id,))],
        "merged_signals": [r["j"] for r in conn.execute("SELECT to_jsonb(g) AS j FROM business_signals g WHERE business_id = %s", (merged_id,))],
        "survivor_signal_keys": [[r["kind"], r["source"], r["evidence_key"]] for r in conn.execute(
            "SELECT kind, source, evidence_key FROM business_signals WHERE business_id = %s", (survivor_id,))],
        "merged_registration": (_row(conn, "SELECT to_jsonb(r) AS j FROM business_registrations r WHERE business_id = %s", merged_id) or {}).get("j"),
        "survivor_had_registration": _row(conn, "SELECT 1 AS x FROM business_registrations WHERE business_id = %s", survivor_id) is not None,
        "superseded_candidates": [],
        "changed": {},
    }

    # Fields: the survivor keeps its values; empty ones are filled from the merged record.
    changes: dict = {}
    prov = dict(s.get("provenance") or {})
    for col in FILL_COLUMNS:
        if s.get(col) in (None, "", [], {}) and m.get(col) not in (None, "", [], {}):
            changes[col] = m[col]
            if col in (m.get("provenance") or {}):
                prov[col] = m["provenance"][col]
    cats = list(dict.fromkeys([*(s.get("categories") or []), *(m.get("categories") or [])]))
    if cats != (s.get("categories") or []):
        changes["categories"] = cats
    if s.get("status") == "new" and m.get("status") not in ("new", None):
        changes["status"] = m["status"]
    aliases: list[tuple[str, str]] = []
    take_ids: dict = {}
    for src, col in STRONG_IDS:
        if m.get(col):
            if s.get(col):
                aliases.append((src, m[col]))
            else:
                take_ids[col] = m[col]
                if col == "google_data_id":
                    take_ids["google_place_id"] = m.get("google_place_id")
    snapshot["changed"] = {col: {"old": s.get(col), "new": val} for col, val in {**changes, **take_ids}.items()}
    if changes or take_ids:
        snapshot["changed"]["provenance"] = {"old": s.get("provenance"), "new": prov}

    log_id = _row(conn, """INSERT INTO merge_log (workspace_id, survivor_id, merged_business_id, candidate_id, search_id, mode, score,
                                                  snapshot, user_id, created_at)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now()) RETURNING id""",
                  ws, survivor_id, merged_id, candidate_id, search_id, mode, score, json.dumps(snapshot, default=str), user_id)["id"]

    # Move relations to the survivor.
    conn.execute(
        """INSERT INTO business_contacts AS bc (business_id, kind, value, label, source, source_url, origin, seen_in, verdict,
                                               confidence, verify_detail, verified_at, checked_at)
           SELECT %s, kind, value, label, source, source_url, origin, seen_in, verdict, confidence, verify_detail, verified_at, checked_at
             FROM business_contacts WHERE business_id = %s
           ON CONFLICT (business_id, kind, value) DO UPDATE SET
               seen_in = (SELECT COALESCE(jsonb_agg(DISTINCT e), '[]'::jsonb) FROM jsonb_array_elements(bc.seen_in || EXCLUDED.seen_in) e),
               origin = CASE WHEN EXCLUDED.origin = 'published' THEN 'published' ELSE bc.origin END""",
        (survivor_id, merged_id),
    )
    conn.execute("""INSERT INTO business_sources (business_id, source_record_id) SELECT %s, source_record_id FROM business_sources
                     WHERE business_id = %s ON CONFLICT DO NOTHING""", (survivor_id, merged_id))
    conn.execute("""INSERT INTO search_business (search_id, business_id) SELECT search_id, %s FROM search_business
                     WHERE business_id = %s ON CONFLICT DO NOTHING""", (survivor_id, merged_id))
    conn.execute("UPDATE business_aliases SET business_id = %s WHERE business_id = %s", (survivor_id, merged_id))
    conn.execute("""INSERT INTO business_signals (workspace_id, business_id, kind, source, evidence_key, observed_at, detected_at,
                                                  evidence_url, summary, data)
                    SELECT workspace_id, %s, kind, source, evidence_key, observed_at, detected_at, evidence_url, summary, data
                      FROM business_signals WHERE business_id = %s
                    ON CONFLICT (business_id, kind, source, evidence_key) DO NOTHING""", (survivor_id, merged_id))
    if not snapshot["survivor_had_registration"]:  # otherwise the merged lead's registry row goes with it
        conn.execute("UPDATE business_registrations SET business_id = %s WHERE business_id = %s", (survivor_id, merged_id))
    sup = conn.execute(
        """UPDATE merge_candidates SET status = 'superseded', updated_at = now()
            WHERE workspace_id = %s AND status = 'pending' AND id IS DISTINCT FROM %s
              AND (business_a_id = %s OR business_b_id = %s) RETURNING id, business_a_id, business_b_id""",
        (ws, candidate_id, merged_id, merged_id),
    ).fetchall()
    snapshot["superseded_candidates"] = [{"id": r["id"], "a": r["business_a_id"], "b": r["business_b_id"]} for r in sup]
    conn.execute("UPDATE merge_log SET snapshot = %s WHERE id = %s", (json.dumps(snapshot, default=str), log_id))

    if take_ids:  # free the unique ids before the survivor takes them
        conn.execute(f"UPDATE businesses SET {', '.join(f'{c} = NULL' for c in take_ids)} WHERE id = %s", (merged_id,))
    conn.execute("DELETE FROM businesses WHERE id = %s", (merged_id,))
    sets = {**changes, **take_ids}
    if sets:
        sets["provenance"] = prov
        _update(conn, survivor_id, sets)
    for src, sid in aliases:
        conn.execute("""INSERT INTO business_aliases (workspace_id, source, source_id, business_id, merge_log_id)
                        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (workspace_id, source, source_id) DO UPDATE
                        SET business_id = EXCLUDED.business_id, merge_log_id = EXCLUDED.merge_log_id""",
                     (ws, src, sid, survivor_id, log_id))
    _rescore(conn, survivor_id, search_id)
    return log_id


_JSON_COLS = {"categories", "provenance", "tech", "site_audit", "score_breakdown"}


def _update(conn, business_id: int, sets: dict) -> None:
    params = {k: (json.dumps(v) if k in _JSON_COLS else v) for k, v in sets.items()}
    assignments = ", ".join(f"{k} = %({k})s" for k in params)
    conn.execute(f"UPDATE businesses SET {assignments}, updated_at = now() WHERE id = %(id__)s", {**params, "id__": business_id})
    if "lat" in sets or "lng" in sets:
        conn.execute("""UPDATE businesses SET geog = CASE WHEN lat IS NULL THEN NULL
                        ELSE ST_SetSRID(ST_MakePoint(lng, lat), 4326)::geography END WHERE id = %s""", (business_id,))


def _rescore(conn, business_id: int, search_id: int | None) -> None:
    from leadforge.runner.searches import rescore  # local import: searches imports scoring, avoid cycles

    params = {}
    if search_id:
        row = conn.execute("SELECT params FROM searches WHERE id = %s", (search_id,)).fetchone()
        params = (row and row["params"]) or {}
    rescore(conn, business_id, {"keywords": [], **params})


def merge_candidate(conn: psycopg.Connection, workspace_id: int, candidate_id: int, user_id: int | None) -> int | None:
    """Merge a reviewed pair (status pending or merging). Returns the merge_log id, or None if it no longer applies."""
    with conn.transaction():
        c = conn.execute("SELECT * FROM merge_candidates WHERE id = %s AND workspace_id = %s FOR UPDATE",
                         (candidate_id, workspace_id)).fetchone()
        if c is None or c["status"] not in ("pending", "merging") or not c["business_a_id"] or not c["business_b_id"]:
            if c is not None and c["status"] == "merging":
                conn.execute("UPDATE merge_candidates SET status = 'superseded', updated_at = now() WHERE id = %s", (candidate_id,))
            return None
        survivor, merged = _choose_survivor(conn, c["business_a_id"], c["business_b_id"])
        log_id = _merge(conn, workspace_id, survivor, merged, mode="manual", score=c["score"], candidate_id=candidate_id,
                        search_id=c["search_id"], user_id=user_id)
        conn.execute("""UPDATE merge_candidates SET status = 'merged', decided_by = %s, decided_at = now(), updated_at = now()
                         WHERE id = %s""", (user_id, candidate_id))
        return log_id


def unmerge(conn: psycopg.Connection, workspace_id: int, merge_log_id: int) -> bool:
    """Undo one merge: recreate the merged business with its original id, contacts, sources and search
    links, and give the survivor back the values it had (only where nothing changed them since)."""
    with conn.transaction():
        log = conn.execute("SELECT * FROM merge_log WHERE id = %s AND workspace_id = %s AND undone_at IS NULL FOR UPDATE",
                           (merge_log_id, workspace_id)).fetchone()
        if log is None or log["survivor_id"] is None:
            return False
        snap, survivor = log["snapshot"], log["survivor_id"]
        merged = snap["merged"]

        current = _row(conn, "SELECT to_jsonb(b) - 'geog' AS j FROM businesses b WHERE id = %s FOR UPDATE", survivor)["j"]
        restore = {col: ch["old"] for col, ch in snap["changed"].items()
                   if json.dumps(current.get(col), sort_keys=True, default=str) == json.dumps(ch["new"], sort_keys=True, default=str)}
        if restore:
            _update(conn, survivor, restore)

        # Strong ids the merged record owned must be free again before it is recreated.
        conn.execute("DELETE FROM business_aliases WHERE merge_log_id = %s", (merge_log_id,))
        conn.execute(
            """INSERT INTO businesses SELECT * FROM jsonb_populate_record(NULL::businesses, %s::jsonb)""",
            (json.dumps(merged, default=str),),
        )
        conn.execute("""UPDATE businesses SET geog = CASE WHEN lat IS NULL THEN NULL
                        ELSE ST_SetSRID(ST_MakePoint(lng, lat), 4326)::geography END WHERE id = %s""", (merged["id"],))
        for c in snap["merged_contacts"]:
            conn.execute("INSERT INTO business_contacts SELECT * FROM jsonb_populate_record(NULL::business_contacts, %s::jsonb) ON CONFLICT DO NOTHING",
                         (json.dumps(c, default=str),))
        survivor_had = {tuple(k) for k in snap.get("survivor_signal_keys", [])}
        for g in snap.get("merged_signals", []):  # older snapshots have none
            conn.execute("INSERT INTO business_signals SELECT * FROM jsonb_populate_record(NULL::business_signals, %s::jsonb) ON CONFLICT DO NOTHING",
                         (json.dumps(g, default=str),))
            if (g["kind"], g["source"], g["evidence_key"]) not in survivor_had:
                conn.execute("DELETE FROM business_signals WHERE business_id = %s AND kind = %s AND source = %s AND evidence_key = %s",
                             (survivor, g["kind"], g["source"], g["evidence_key"]))
        if reg := snap.get("merged_registration"):  # older snapshots have none
            if not snap.get("survivor_had_registration"):
                conn.execute("DELETE FROM business_registrations WHERE id = %s AND business_id = %s", (reg["id"], survivor))
            conn.execute("INSERT INTO business_registrations SELECT * FROM jsonb_populate_record(NULL::business_registrations, %s::jsonb) ON CONFLICT DO NOTHING",
                         (json.dumps(reg, default=str),))
        survivor_before = {(c["kind"], c["value"]): c for c in snap["survivor_contacts"]}
        for c in snap["merged_contacts"]:
            key = (c["kind"], c["value"])
            if key in survivor_before:
                old = survivor_before[key]
                conn.execute("UPDATE business_contacts SET seen_in = %s, origin = %s WHERE business_id = %s AND kind = %s AND value = %s",
                             (json.dumps(old["seen_in"]), old["origin"], survivor, *key))
            else:
                conn.execute("DELETE FROM business_contacts WHERE business_id = %s AND kind = %s AND value = %s", (survivor, *key))
        for sr in snap["merged_sources"]:
            conn.execute("INSERT INTO business_sources (business_id, source_record_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (merged["id"], sr))
            if sr not in snap["survivor_sources"]:
                conn.execute("DELETE FROM business_sources WHERE business_id = %s AND source_record_id = %s", (survivor, sr))
        for sid in snap["merged_searches"]:
            conn.execute("INSERT INTO search_business (search_id, business_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (sid, merged["id"]))
            if sid not in snap["survivor_searches"]:
                conn.execute("DELETE FROM search_business WHERE search_id = %s AND business_id = %s", (sid, survivor))
        if snap["repointed_aliases"]:
            conn.execute("UPDATE business_aliases SET business_id = %s WHERE id = ANY(%s)", (merged["id"], snap["repointed_aliases"]))

        if log["candidate_id"]:
            conn.execute("""UPDATE merge_candidates SET status = 'rejected', business_a_id = %s, business_b_id = %s,
                                   decided_at = now(), updated_at = now() WHERE id = %s""",
                         (min(survivor, merged["id"]), max(survivor, merged["id"]), log["candidate_id"]))
        for sc in snap.get("superseded_candidates", []):
            conn.execute("""UPDATE merge_candidates SET status = 'pending', business_a_id = %s, business_b_id = %s, updated_at = now()
                             WHERE id = %s AND status = 'superseded'
                               AND EXISTS (SELECT 1 FROM businesses WHERE id = %s) AND EXISTS (SELECT 1 FROM businesses WHERE id = %s)""",
                         (sc["a"], sc["b"], sc["id"], sc["a"], sc["b"]))
        conn.execute("UPDATE merge_log SET undone_at = now() WHERE id = %s", (merge_log_id,))
        _rescore(conn, survivor, log["search_id"])
        _rescore(conn, merged["id"], log["search_id"])
        return True
