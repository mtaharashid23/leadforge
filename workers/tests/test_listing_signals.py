"""Newly opened + new website signals (Phase 4 plan Task 3)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx

from leadforge import signals
from leadforge.common.models import SourceRecord
from leadforge.connectors.osm import overpass
from leadforge.enrich import rdap
from leadforge.resolve.merge import upsert_business

NOW = datetime.now(timezone.utc)


def _search(conn, ws, **extra):
    params = {"keywords": ["gym"], "lat": 25.2, "lng": 55.27, "radius_km": 1, "country": "AE", "sources": ["fsq"], **extra}
    return conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING *",
                        (ws, json.dumps(params))).fetchone()


def test_listing_dates_from_foursquare_and_osm_become_new_listing_signals(conn, workspace_id):
    s = _search(conn, workspace_id)
    recent = (NOW - timedelta(days=40)).date().isoformat()
    cases = [
        SourceRecord(source="fsq", source_id="f-new", name="New Gym", categories=["Gym"], lat=25.2, lng=55.27, extra={"date_created": recent}),
        SourceRecord(source="fsq", source_id="f-old", name="Old Gym", categories=["Gym"], lat=25.201, lng=55.27, extra={"date_created": "2019-03-01"}),
        SourceRecord(source="osm", source_id="node/9", name="Iron Box", categories=["fitness_centre"], lat=25.202, lng=55.27,
                     extra={"start_date": recent[:7]}),  # YYYY-MM
        SourceRecord(source="osm", source_id="node/10", name="Year Gym", categories=["fitness_centre"], lat=25.203, lng=55.27,
                     extra={"start_date": str(NOW.year)}),  # year only: evidence, undated
    ]
    got = {}
    for rec in cases:
        bid, _ = upsert_business(conn, workspace_id, s["id"], rec, "AE")
        signals.from_listing(conn, workspace_id, bid, rec)
        got[rec.name] = signals.for_business(conn, bid)
    assert [g["summary"] for g in got["New Gym"]] == [f"Listed on Foursquare in {(NOW - timedelta(days=40)).strftime('%B %Y')}"]
    assert got["New Gym"][0]["kind"] == "new_listing" and got["New Gym"][0]["observed_at"].date().isoformat() == recent
    assert got["Old Gym"] == []  # older than a year: not "new"
    assert got["Iron Box"][0]["source"] == "osm" and got["Iron Box"][0]["observed_at"] is not None
    assert got["Year Gym"][0]["observed_at"] is None and "opened in" in got["Year Gym"][0]["summary"].lower()


def test_osm_parser_keeps_start_date():
    [rec] = overpass.parse({"elements": [{"type": "node", "id": 1, "lat": 1, "lon": 2,
                                          "tags": {"name": "Fresh Cafe", "amenity": "cafe", "start_date": "2026-09-15"}}]})
    assert rec.extra["start_date"] == "2026-09-15"


def test_business_first_seen_in_a_scheduled_rerun_is_new_but_not_on_the_first_run(conn, workspace_id):
    saved = conn.execute("""INSERT INTO saved_searches (workspace_id, name, params, frequency, active, next_run_at, created_at, updated_at)
                            VALUES (%s, 'gyms', '{}', 'weekly', true, now() + interval '7 days', now(), now()) RETURNING id""",
                         (workspace_id,)).fetchone()["id"]
    first = _search(conn, workspace_id)
    conn.execute("UPDATE searches SET saved_search_id=%s WHERE id=%s", (saved, first["id"]))
    a, _ = upsert_business(conn, workspace_id, first["id"], SourceRecord(source="osm", source_id="node/1", name="A Gym", categories=["gym"], lat=25.2, lng=55.27, extra={}), "AE")
    signals.from_rerun(conn, workspace_id, a, {**first, "saved_search_id": saved})
    assert signals.for_business(conn, a) == []  # everything is "new" on a first run

    second = _search(conn, workspace_id)
    conn.execute("UPDATE searches SET saved_search_id=%s WHERE id=%s", (saved, second["id"]))
    b, _ = upsert_business(conn, workspace_id, second["id"], SourceRecord(source="osm", source_id="node/2", name="B Gym", categories=["gym"], lat=25.21, lng=55.27, extra={}), "AE")
    upsert_business(conn, workspace_id, second["id"], SourceRecord(source="osm", source_id="node/1", name="A Gym", categories=["gym"], lat=25.2, lng=55.27, extra={}), "AE")
    for bid in (a, b):
        signals.from_rerun(conn, workspace_id, bid, {**second, "saved_search_id": saved})
    assert [s["summary"] for s in signals.for_business(conn, b)] == ["New since your last scheduled run"]
    assert signals.for_business(conn, a) == []  # seen before


def test_rdap_registration_date_is_cached_and_never_raises(conn):
    calls = []

    def handler(req):
        calls.append(str(req.url))
        if "fresh.example" in str(req.url):
            return httpx.Response(200, json={"events": [{"eventAction": "last changed", "eventDate": "2026-10-01T00:00:00Z"},
                                                        {"eventAction": "registration", "eventDate": "2026-06-15T10:00:00Z"}]})
        if "nordap.pk" in str(req.url):
            return httpx.Response(404)
        return httpx.Response(200, text="not json")

    t = httpx.MockTransport(handler)
    assert rdap.registered_at(conn, "fresh.example", transport=t) == datetime(2026, 6, 15, 10, tzinfo=timezone.utc)
    assert rdap.registered_at(conn, "fresh.example", transport=t) == datetime(2026, 6, 15, 10, tzinfo=timezone.utc)
    assert len(calls) == 1  # second answer from the cache
    assert rdap.registered_at(conn, "nordap.pk", transport=t) is None
    assert rdap.registered_at(conn, "broken.example", transport=t) is None
    assert rdap.registered_at(conn, "", transport=t) is None


def test_new_domain_signal_only_for_domains_registered_in_the_last_year(conn, workspace_id, monkeypatch):
    s = _search(conn, workspace_id)
    bid, _ = upsert_business(conn, workspace_id, s["id"], SourceRecord(source="osm", source_id="node/5", name="Site Gym", categories=["gym"],
                             lat=25.2, lng=55.27, website="https://fresh.example", extra={}), "AE")
    monkeypatch.setattr(rdap, "registered_at", lambda conn, d, **kw: NOW - timedelta(days=100))
    signals.from_domain(conn, workspace_id, bid, "fresh.example")
    [g] = signals.for_business(conn, bid)
    assert g["kind"] == "new_domain" and g["source"] == "rdap" and "fresh.example" in g["evidence_url"]
    monkeypatch.setattr(rdap, "registered_at", lambda conn, d, **kw: NOW - timedelta(days=900))
    signals.from_domain(conn, workspace_id, bid, "old.example")
    assert len(signals.for_business(conn, bid)) == 1
