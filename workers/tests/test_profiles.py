"""Niche profiles drive discovery and scoring (Phase 3 plan Task 1)."""

from __future__ import annotations

import json

from leadforge import profiles
from leadforge.jobs import osm_area
from leadforge.runner.main import run_once
from leadforge.scoring.score import score

PROFILE = {"id": 1, "name": "Embroidery", "synonyms": ["custom embroidery", "patch maker", "workwear", "team uniforms"],
           "exclusions": ["sewing machine"], "need_signals": [], "offer": "Digitizing"}
PARAMS = {"keywords": ["embroidery shop", "screen printing"], "lat": 25.2, "lng": 55.27, "radius_km": 1, "country": "AE",
          "sources": ["maps", "osm"], "profile": PROFILE}


def test_maps_gets_keywords_plus_two_synonyms_other_sources_get_all():
    assert profiles.maps_queries(PARAMS) == ["embroidery shop", "screen printing", "custom embroidery", "patch maker"]
    assert profiles.all_terms(PARAMS)[-2:] == ["workwear", "team uniforms"]
    assert profiles.maps_queries({**PARAMS, "profile": None}) == PARAMS["keywords"]


def test_exclusions_match_whole_phrases_in_any_script():
    assert profiles.excluded("Al Noor Sewing Machine Center", [], PARAMS) == "sewing machine"
    assert profiles.excluded("Stitch Embroidery", ["Sewing machines store"], PARAMS) is None  # "machines" != "machine"
    assert profiles.excluded("Anything", [], {**PARAMS, "profile": None}) is None


def _biz(**kw):
    base = {"name": "Stitch Embroidery", "categories": ["Embroidery shop"], "website": "https://stitch.ae", "enrich_note": "ok",
            "site_audit": {"issues": ["no_viewport", "no_analytics"]}, "tech": [], "rating": 4.6, "review_count": None,
            "phone_verdict": "verified"}
    return {**base, **kw}


def test_need_follows_the_profile_signals():
    contacts = [{"kind": "email", "value": "a@stitch.ae", "verdict": "likely_valid"}]
    web = score(_biz(), contacts, ["embroidery shop"], need_signals=["no_website", "site_issues", "no_analytics"])
    assert web.parts["need"] == 4 and web.reasons["need"] == "no analytics"  # 2 site issues = 3, not a strong signal

    embroidery = score(_biz(), contacts, ["embroidery shop"], need_signals=[])
    assert embroidery.parts["need"] is None and "need" not in embroidery.measured  # renormalised over the rest

    booking = score(_biz(rating=3.2), contacts, ["embroidery shop"], need_signals=["no_booking", "low_rating"])
    assert booking.parts["need"] == 5 and "low rating" in booking.reasons["need"]


def test_excluded_business_gets_zero_fit():
    r = score(_biz(name="Brother Sewing Machine"), [], ["embroidery shop"], exclusion="sewing machine")
    assert r.parts["fit"] == 0 and "sewing machine" in r.reasons["fit"]


def _search(conn, workspace_id, params):
    sid = conn.execute("INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s,'leads',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'search.orchestrate',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid})))
    return sid


def test_orchestrator_queues_maps_cells_for_profile_synonyms(conn, workspace_id):
    sid = _search(conn, workspace_id, PARAMS)
    run_once(conn, "w1")
    queries = {r["query"] for r in conn.execute("SELECT DISTINCT query FROM grid_cells WHERE search_id=%s", (sid,))}
    assert queries == {"embroidery shop", "screen printing", "custom embroidery", "patch maker"}


def test_osm_import_skips_excluded_businesses(conn, workspace_id, monkeypatch):
    sid = _search(conn, workspace_id, {**PARAMS, "sources": ["osm"]})
    run_once(conn, "w1")  # orchestrate -> osm.area
    sent = {}

    def fake_fetch(q, **kw):
        sent["q"] = q
        return {"elements": [
            {"type": "node", "id": 1, "lat": 25.2, "lon": 55.27, "tags": {"name": "Stitch Embroidery", "craft": "embroiderer"}},
            {"type": "node", "id": 2, "lat": 25.2001, "lon": 55.27, "tags": {"name": "Gulf Sewing Machine Co", "shop": "sewing"}},
        ]}

    monkeypatch.setattr(osm_area.overpass, "fetch", fake_fetch)
    run_once(conn, "w1")

    assert [r["name"] for r in conn.execute("SELECT name FROM businesses")] == ["Stitch Embroidery"]
    assert "team uniforms" in sent["q"] and ('"craft"="embroiderer"' in sent["q"])
