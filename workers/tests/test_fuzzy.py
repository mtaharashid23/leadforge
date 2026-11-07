"""Fuzzy dedupe + review queue + undo (Phase 2 plan Task 5, spec §9 step 4)."""

from __future__ import annotations

import json

import pytest

from leadforge.common.models import SourceRecord
from leadforge.resolve import fuzzy
from leadforge.resolve.merge import upsert_business

PARAMS = {"keywords": ["restaurant"], "lat": 31.52, "lng": 74.35, "radius_km": 2, "country": "PK", "sources": ["maps", "osm"]}
M_PER_DEG_LAT = 111_320


@pytest.fixture
def search(conn, workspace_id):
    return conn.execute(
        "INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s, 'leads', %s, now(), now()) RETURNING id",
        (workspace_id, json.dumps(PARAMS)),
    ).fetchone()["id"]


def maps(i, name, north_m=0.0, phone=None, website=None, address="MM Alam Road, Gulberg III, Lahore"):
    return SourceRecord(source="google_maps", source_id=f"0x1:0x{i:x}", name=name, categories=["Restaurant"],
                        address=address, lat=31.52 + north_m / M_PER_DEG_LAT, lng=74.35, phone_raw=phone, website=website,
                        rating=4.3, extra={"place_id": f"ChIJ{i:024d}"})


def osm(i, name, north_m=0.0, phone=None, website=None, address="MM Alam Road, Gulberg, Lahore"):
    return SourceRecord(source="osm", source_id=f"node/{i}", name=name, categories=["restaurant"], address=address,
                        lat=31.52 + north_m / M_PER_DEG_LAT, lng=74.35, phone_raw=phone, website=website, extra={})


def add(conn, ws, sid, rec):
    bid, _ = upsert_business(conn, ws, sid, rec, "PK")
    return bid


def count(conn, sql, *args):
    return conn.execute(sql, args).fetchone()["n"]


# --- scoring ----------------------------------------------------------------------------------

def test_trigram_similarity_and_core_names():
    assert fuzzy.similarity("salt n pepper", "salt n pepper") == 1.0
    assert fuzzy.similarity("", "abc") == 0.0
    assert fuzzy.core_name("Dr. Ali Dental Clinic & Hospital") == "ali"
    assert fuzzy.core_name("The Restaurant") == "the restaurant"  # nothing distinctive left → keep the full name


def test_name_similarity_handles_spacing_and_containment():
    assert fuzzy.name_similarity("Chaikhana", "Chai Khana Gulberg", frozenset({"gulberg"})) >= 0.8  # area word learned per run
    assert fuzzy.name_similarity("Cafe Aylanto", "Aylanto Gulberg") >= 0.8
    assert fuzzy.name_similarity("Monal Restaurant", "Cosa Nostra Restaurant") < 0.3
    # salon niche (Lahore, 2026-11-07): generic trade words must not make two salons look alike
    assert fuzzy.name_similarity("Defence Hair Salon", "Deluxe Hair Saloon") < 0.5
    assert fuzzy.name_similarity("Godian", "Godian Hair Saloon") >= 0.95
    assert fuzzy.name_similarity("Hadiqa Kiani Signature Saloon (HKS)", "Hadiqa Kiani Salon") >= 0.88


def test_score_rules():
    same = fuzzy.score(name_sim=0.95, dist_m=10, addr_sim=0.6, same_contact=False)
    assert same >= 0.95  # near-identical name within 30 m
    neighbours = fuzzy.score(name_sim=0.2, dist_m=15, addr_sim=0.9, same_contact=False)
    assert neighbours < fuzzy.REVIEW_AT


# --- matching against the database -------------------------------------------------------------

def test_same_place_similar_name_from_two_sources_auto_merges(conn, workspace_id, search):
    a = add(conn, workspace_id, search, maps(1, "Salt'n Pepper Village", phone="+92 42 35761234"))
    b = add(conn, workspace_id, search, osm(2, "Salt n Pepper Village Restaurant", north_m=18, website="https://saltnpepper.com.pk"))
    assert a != b

    result = fuzzy.run(conn, workspace_id, search)

    assert result.auto_merged == 1 and result.queued == 0
    survivor = conn.execute("SELECT * FROM businesses WHERE workspace_id = %s", (workspace_id,)).fetchall()
    assert len(survivor) == 1
    s = survivor[0]
    assert s["google_data_id"] == "0x1:0x1" and s["osm_id"] == "node/2" and s["website"] == "https://saltnpepper.com.pk"
    assert s["phone_e164"] == "+924235761234"
    assert count(conn, "SELECT count(*) AS n FROM business_sources WHERE business_id = %s", s["id"]) == 2
    log = conn.execute("SELECT mode, merged_business_id FROM merge_log").fetchone()
    assert log["mode"] == "auto" and log["merged_business_id"] in (a, b)
    assert conn.execute("SELECT status FROM merge_candidates").fetchone()["status"] == "auto_merged"


def test_two_google_ids_never_auto_merge(conn, workspace_id, search):
    add(conn, workspace_id, search, maps(1, "Cafe Aylanto"))
    add(conn, workspace_id, search, maps(2, "Cafe Aylanto Gulberg", north_m=8))

    result = fuzzy.run(conn, workspace_id, search)

    assert result.auto_merged == 0 and result.queued == 1
    c = conn.execute("SELECT status, features FROM merge_candidates").fetchone()
    assert c["status"] == "pending" and c["features"]["conflict"] == "google_maps"
    assert count(conn, "SELECT count(*) AS n FROM businesses") == 2


def test_different_businesses_in_one_building_are_not_matched(conn, workspace_id, search):
    add(conn, workspace_id, search, maps(1, "Monal Restaurant"))
    add(conn, workspace_id, search, osm(2, "Cosa Nostra Restaurant", north_m=12))

    assert fuzzy.run(conn, workspace_id, search).queued == 0
    assert count(conn, "SELECT count(*) AS n FROM merge_candidates") == 0


def test_branches_far_apart_are_not_matched(conn, workspace_id, search):
    add(conn, workspace_id, search, maps(1, "Butt Karahi"))
    add(conn, workspace_id, search, osm(2, "Butt Karahi", north_m=600))

    assert fuzzy.run(conn, workspace_id, search).queued == 0
    assert count(conn, "SELECT count(*) AS n FROM businesses") == 2


def test_rerun_is_idempotent_and_respects_rejections(conn, workspace_id, search):
    add(conn, workspace_id, search, maps(1, "Cafe Aylanto"))
    add(conn, workspace_id, search, maps(2, "Cafe Aylanto Gulberg", north_m=8))
    fuzzy.run(conn, workspace_id, search)
    conn.execute("UPDATE merge_candidates SET status = 'rejected'")

    assert fuzzy.run(conn, workspace_id, search).queued == 0
    assert conn.execute("SELECT status FROM merge_candidates").fetchone()["status"] == "rejected"


def test_manual_merge_then_listing_found_again_resolves_to_survivor(conn, workspace_id, search):
    a = add(conn, workspace_id, search, maps(1, "Cafe Aylanto", phone="+92 42 35750001"))
    b = add(conn, workspace_id, search, maps(2, "Cafe Aylanto Gulberg", north_m=8))
    fuzzy.run(conn, workspace_id, search)
    cand = conn.execute("SELECT id FROM merge_candidates").fetchone()["id"]

    log_id = fuzzy.merge_candidate(conn, workspace_id, cand, user_id=None)

    assert count(conn, "SELECT count(*) AS n FROM businesses") == 1
    assert conn.execute("SELECT status FROM merge_candidates").fetchone()["status"] == "merged"
    assert conn.execute("SELECT mode FROM merge_log WHERE id = %s", (log_id,)).fetchone()["mode"] == "manual"
    survivor = conn.execute("SELECT id FROM businesses").fetchone()["id"]
    # the merged-away Google listing shows up in a later search: it must land on the survivor
    again, created = upsert_business(conn, workspace_id, search, maps(2 if survivor == a else 1, "Cafe Aylanto Gulberg", north_m=8), "PK")
    assert again == survivor and created is False
    assert {a, b} >= {survivor}


def test_unmerge_restores_snapshot(conn, workspace_id, search):
    a = add(conn, workspace_id, search, maps(1, "Salt'n Pepper Village", phone="+92 42 35761234"))
    b = add(conn, workspace_id, search, osm(2, "Salt n Pepper Village Restaurant", north_m=18, website="https://saltnpepper.com.pk"))
    conn.execute("INSERT INTO business_contacts (business_id, kind, value, source, seen_in) VALUES (%s, 'email', 'info@saltnpepper.com.pk', 'website', '[\"website\"]')", (b,))
    before = {r["id"]: r for r in conn.execute("SELECT id, name, osm_id, google_data_id, website, phone_e164 FROM businesses")}
    fuzzy.run(conn, workspace_id, search)
    log_id = conn.execute("SELECT id FROM merge_log").fetchone()["id"]

    fuzzy.unmerge(conn, workspace_id, log_id)

    after = {r["id"]: r for r in conn.execute("SELECT id, name, osm_id, google_data_id, website, phone_e164 FROM businesses")}
    assert after == before
    assert count(conn, "SELECT count(*) AS n FROM business_contacts WHERE business_id = %s AND kind = 'email'", b) == 1
    assert count(conn, "SELECT count(*) AS n FROM business_contacts WHERE business_id = %s AND kind = 'email'", a) == 0
    assert count(conn, "SELECT count(*) AS n FROM business_sources WHERE business_id = %s", a) == 1
    assert count(conn, "SELECT count(*) AS n FROM business_sources WHERE business_id = %s", b) == 1
    assert count(conn, "SELECT count(*) AS n FROM search_business WHERE search_id = %s", search) == 2
    assert conn.execute("SELECT undone_at FROM merge_log").fetchone()["undone_at"] is not None
    assert conn.execute("SELECT status FROM merge_candidates").fetchone()["status"] == "rejected"
    assert fuzzy.run(conn, workspace_id, search).auto_merged == 0  # an undone merge is never redone automatically


def test_pending_pair_that_no_longer_scores_leaves_the_queue(conn, workspace_id, search):
    add(conn, workspace_id, search, maps(1, "Cafe Aylanto"))
    add(conn, workspace_id, search, maps(2, "Cafe Aylanto Gulberg", north_m=8))
    fuzzy.run(conn, workspace_id, search)
    conn.execute("UPDATE businesses SET name = 'Monal' WHERE google_data_id = '0x1:0x2'")

    fuzzy.run(conn, workspace_id, search)

    assert conn.execute("SELECT status FROM merge_candidates").fetchone()["status"] == "superseded"


def test_names_in_other_scripts_and_languages():
    # Arabic script vs its Latin spelling, generic words in Arabic/German/French dropped
    assert fuzzy.name_similarity("مطعم البيك", "Al Baik Restaurant") >= 0.6
    assert fuzzy.core_name("Zahnarztpraxis Dr. Müller GmbH") == "muller"
    assert fuzzy.core_name("Pharmacie du Centre") in ("pharmacie du centre",)  # all generic -> keep the full name
    assert fuzzy.core_name("Clínica Dental Sonrisa") == "sonrisa"


def test_area_words_are_learned_from_addresses():
    addrs = ["Shop 4, Dubai Marina, Dubai", "Marina Walk, Dubai Marina, Dubai", "JBR, Dubai", "Al Barsha, Dubai", None]
    words = fuzzy.area_words(addrs, "Dubai Marina")
    assert {"dubai", "marina"} <= words and "jbr" not in words
    assert fuzzy.name_similarity("Marina Smiles Dental", "Smiles Dental Clinic", words) >= 0.95


def test_near_identical_osm_or_fsq_twins_auto_merge_but_google_twins_never(conn, workspace_id, search):
    add(conn, workspace_id, search, osm(10, "Media OnClick"))
    add(conn, workspace_id, search, osm(11, "Media OnClick", north_m=5))
    add(conn, workspace_id, search, maps(12, "Cafe Aylanto", north_m=400))
    add(conn, workspace_id, search, maps(13, "Cafe Aylanto", north_m=405))

    result = fuzzy.run(conn, workspace_id, search)

    assert result.auto_merged == 1 and result.queued == 1
    assert count(conn, "SELECT count(*) AS n FROM businesses WHERE osm_id IS NOT NULL OR name = 'Media OnClick'") == 1
    assert count(conn, "SELECT count(*) AS n FROM businesses WHERE google_data_id IS NOT NULL") == 2
    assert count(conn, "SELECT count(*) AS n FROM business_aliases WHERE source = 'osm'") == 1  # second OSM id remembered


def test_merge_keeps_the_merged_records_signals_and_unmerge_gives_them_back(conn, workspace_id, search):
    """Review finding: business_signals were cascade-deleted with the merged business."""
    from leadforge import signals
    from leadforge.resolve import fuzzy

    sid = search
    a = add(conn, workspace_id, sid, maps(1, "Stitch House"))
    b = add(conn, workspace_id, sid, osm(2, "Stitch House Embroidery", north_m=900))
    signals.record(conn, workspace_id, b, "hiring", "site", key="k", summary="Hiring: digitizer")
    log_id = fuzzy._merge(conn, workspace_id, a, b, mode="manual", score=1.0, search_id=sid, candidate_id=None, user_id=None)
    assert [s["summary"] for s in signals.for_business(conn, a)] == ["Hiring: digitizer"]
    fuzzy.unmerge(conn, workspace_id, log_id)
    assert [s["summary"] for s in signals.for_business(conn, b)] == ["Hiring: digitizer"]
