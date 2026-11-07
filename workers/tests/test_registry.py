"""Company registry plugins (Phase 4 plan Task 7): Companies House match rules, the lookup job, the
new_company signal, rate limits, a refused key, and merge/unmerge keeping the registry row."""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta

import httpx
import pytest

from leadforge.common.models import SourceRecord
from leadforge.connectors import registry
from leadforge.connectors.registry import companies_house as ch
from leadforge.resolve.merge import upsert_business

PARAMS = {"keywords": ["florist"], "lat": 53.7997, "lng": -1.5492, "radius_km": 3, "country": "GB",
          "place_label": "Leeds, West Yorkshire, England, United Kingdom", "sources": ["osm"]}


def item(title, number, postal_code, locality="Leeds", status="active", created="2019-03-01"):
    return {"title": title, "company_number": number, "company_status": status, "date_of_creation": created,
            "company_type": "ltd", "address": {"address_line_1": "1 Some Street", "locality": locality, "postal_code": postal_code}}


LEAD = {"name": "Bloom & Wild Flowers", "address": "14 Call Lane, Leeds LS1 6DT"}


def test_names_drop_legal_suffixes_and_postcodes_are_read_from_addresses():
    assert ch.norm_name("The Bloom & Wild Flowers Ltd") == ch.norm_name("BLOOM AND WILD FLOWERS LIMITED") == ("bloom", "wild", "flowers")
    assert ch.postcode("14 Call Lane, Leeds LS1 6DT") == ("LS1", "LS1 6DT")
    assert ch.postcode("ls16dt") == ("LS1", "LS1 6DT") and ch.postcode("no postcode here") is None


def test_pick_prefers_the_closest_registered_office_and_refuses_ties():
    same = item("BLOOM & WILD FLOWERS LTD", "100", "LS1 6DT")
    district = item("BLOOM AND WILD FLOWERS LIMITED", "200", "LS1 4AP")
    town = item("Bloom & Wild Flowers Ltd", "300", "LS17 8AA")
    assert ch.pick(LEAD, PARAMS, [town, district, same])[1:] == (same, "same postcode")
    assert ch.pick(LEAD, PARAMS, [town, district])[1:] == (district, "same postcode district")
    assert ch.pick(LEAD, PARAMS, [town])[2] == "registered office in Leeds"
    # same name with the office in another town, a different name: no match
    london = item("BLOOM & WILD FLOWERS LTD", "400", "EC1A 1BB", locality="London")
    other = item("BLOOM & WILD EVENTS LTD", "600", "LS1 6DT")
    assert ch.pick(LEAD, PARAMS, [london, other])[0] == "no_match"
    # a dissolved company is never the business; at the exact postcode it marks the listing as out of date
    gone = item("BLOOM & WILD FLOWERS LTD", "500", "LS1 6DT", status="dissolved")
    gone_district = item("BLOOM & WILD FLOWERS LTD", "510", "LS1 4AP", status="dissolved")
    assert ch.pick(LEAD, PARAMS, [london, gone, other])[:2] == ("dissolved", gone)
    assert ch.pick(LEAD, PARAMS, [gone, town])[:2] == ("matched", town)  # a live company wins over a dissolved one
    assert ch.pick(LEAD, PARAMS, [gone_district])[0] == "no_match"
    # two different companies equally close: ambiguous, never a guess
    twin = item("Bloom and Wild Flowers Limited", "700", "LS17 9ZZ")
    assert ch.pick(LEAD, PARAMS, [town, twin])[0] == "ambiguous"


def _api(calls: list, *, search=None, profile=None, status=200):
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if status != 200:
            return httpx.Response(status)
        if request.url.path == "/search/companies":
            return httpx.Response(200, json={"items": search or []})
        if request.url.path.startswith("/company/"):
            return httpx.Response(200, json=profile or {})
        return httpx.Response(404)
    return httpx.MockTransport(handle)


def test_lookup_sends_the_key_as_basic_user_and_reads_the_profile():
    calls: list = []
    created = (date.today() - timedelta(days=40)).isoformat()
    t = _api(calls, search=[item("BLOOM & WILD FLOWERS LTD", "12345678", "LS1 6DT", created=created)],
             profile={"company_name": "BLOOM & WILD FLOWERS LTD", "company_status": "active", "type": "ltd", "date_of_creation": created,
                      "sic_codes": ["47760"], "registered_office_address": {"address_line_1": "14 Call Lane", "locality": "Leeds", "postal_code": "LS1 6DT"}})
    found = ch.CompaniesHouse("test-key", transport=t).lookup(LEAD, PARAMS)
    assert calls[0].headers["authorization"] == "Basic " + base64.b64encode(b"test-key:").decode()
    assert found.outcome == "matched" and found.company_number == "12345678" and found.match_reason == "same postcode"
    assert found.sic_codes[0]["code"] == "47760" and "flowers" in found.sic_codes[0]["label"]
    assert found.registered_address == "14 Call Lane, Leeds, LS1 6DT"
    assert found.source_url == "https://find-and-update.company-information.service.gov.uk/company/12345678"


def test_registry_is_off_without_a_key_or_outside_the_uk(monkeypatch):
    assert registry.for_country("GB") is None
    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "k")
    assert registry.for_country("gb") is not None and registry.for_country("PK") is None


@pytest.fixture
def uk_search(conn, workspace_id):
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, progress, created_at, updated_at) VALUES (%s,'leads','running',%s,'{}',now(),now()) RETURNING id",
                       (workspace_id, json.dumps(PARAMS))).fetchone()["id"]
    return conn.execute("SELECT * FROM searches WHERE id = %s", (sid,)).fetchone()


def _lead(conn, ws, sid, name="Bloom & Wild Flowers", n=1):
    rec = SourceRecord(source="osm", source_id=f"node/{n}", name=name, categories=["florist"], address=LEAD["address"],
                       lat=53.797, lng=-1.541, extra={})
    return upsert_business(conn, ws, sid, rec, "GB")[0]


def _run_registry_jobs(conn):
    from leadforge.runner.main import run_once

    conn.execute("DELETE FROM worker_jobs WHERE type <> 'registry.lookup'")
    while conn.execute("SELECT 1 FROM worker_jobs WHERE status = 'queued' AND run_after <= now()").fetchone():
        run_once(conn, "w1")


def test_lookup_job_stores_the_match_and_a_recent_company_is_a_buying_signal(conn, workspace_id, uk_search, monkeypatch):
    from leadforge import signals
    from leadforge.jobs.common import after_upsert

    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "k")
    created = (date.today() - timedelta(days=40)).isoformat()
    calls: list = []
    monkeypatch.setattr(ch, "DEFAULT_TRANSPORT", _api(calls, search=[item("BLOOM & WILD FLOWERS LTD", "12345678", "LS1 6DT", created=created)],
                                                       profile={"company_name": "BLOOM & WILD FLOWERS LTD", "company_status": "active",
                                                                "date_of_creation": created, "sic_codes": ["47760"]}))
    bid = _lead(conn, workspace_id, uk_search["id"])
    after_upsert(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)

    row = conn.execute("SELECT * FROM business_registrations WHERE business_id = %s", (bid,)).fetchone()
    assert (row["outcome"], row["company_number"], row["legal_name"], row["workspace_id"]) == ("matched", "12345678", "BLOOM & WILD FLOWERS LTD", workspace_id)
    sig = signals.for_business(conn, bid)
    assert [(s["kind"], s["source"]) for s in sig] == [("new_company", "companies_house")]
    assert "incorporated" in sig[0]["summary"] and sig[0]["evidence_url"].endswith("/company/12345678")
    assert conn.execute("SELECT score_breakdown FROM businesses WHERE id = %s", (bid,)).fetchone()["score_breakdown"]

    # asked again within 90 days (another search, next month's job): answered from the stored row
    n = len(calls)
    conn.execute("DELETE FROM worker_jobs")
    after_upsert(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)
    assert len(calls) == n


def test_an_old_company_gives_no_signal_and_no_match_is_remembered(conn, workspace_id, uk_search, monkeypatch):
    from leadforge import signals
    from leadforge.jobs.registry_jobs import queue_lookup

    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "k")
    calls: list = []
    monkeypatch.setattr(ch, "DEFAULT_TRANSPORT", _api(calls, search=[item("BLOOM & WILD FLOWERS LTD", "1", "LS1 6DT", created="2009-01-01"),
                                                                      item("PETAL PUSHERS LTD", "2", "LS1 6DT")],
                                                       profile={"company_name": "BLOOM & WILD FLOWERS LTD", "date_of_creation": "2009-01-01"}))
    old, unknown = _lead(conn, workspace_id, uk_search["id"]), _lead(conn, workspace_id, uk_search["id"], "Rose Garden Florist", n=2)
    for bid in (old, unknown):
        queue_lookup(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)
    assert signals.for_business(conn, old) == []
    outcomes = {r["business_id"]: r["outcome"] for r in conn.execute("SELECT business_id, outcome FROM business_registrations")}
    assert outcomes == {old: "matched", unknown: "no_match"}


def test_rate_limit_defers_and_a_refused_key_leaves_a_note(conn, workspace_id, uk_search, monkeypatch):
    from leadforge.jobs.registry_jobs import queue_lookup

    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "k")
    bid = _lead(conn, workspace_id, uk_search["id"])
    monkeypatch.setattr(ch, "DEFAULT_TRANSPORT", _api([], status=429))
    queue_lookup(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)
    job = conn.execute("SELECT status, run_after > now() + interval '4 minutes' AS later FROM worker_jobs WHERE type = 'registry.lookup'").fetchone()
    assert job["status"] == "queued" and job["later"]

    conn.execute("DELETE FROM worker_jobs")
    monkeypatch.setattr(ch, "DEFAULT_TRANSPORT", _api([], status=401))
    queue_lookup(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)
    note = conn.execute("SELECT progress->>'registry_note' AS n FROM searches WHERE id = %s", (uk_search["id"],)).fetchone()["n"]
    assert "refused" in note and "COMPANIES_HOUSE_API_KEY" in note
    assert conn.execute("SELECT count(*) AS n FROM business_registrations").fetchone()["n"] == 0


def test_merge_moves_the_registry_row_and_unmerge_gives_it_back(conn, workspace_id, uk_search):
    from leadforge.resolve import fuzzy

    a = _lead(conn, workspace_id, uk_search["id"], "Bloom Flowers", n=1)
    b = _lead(conn, workspace_id, uk_search["id"], "Bloom & Wild Flowers", n=2)
    conn.execute("""INSERT INTO business_registrations (workspace_id, business_id, registry, outcome, company_number, fetched_at, created_at, updated_at)
                    VALUES (%s, %s, 'companies_house', 'matched', '12345678', now(), now(), now())""", (workspace_id, b))
    log_id = fuzzy._merge(conn, workspace_id, a, b, mode="manual", score=1.0, search_id=uk_search["id"], candidate_id=None, user_id=None)
    assert conn.execute("SELECT business_id FROM business_registrations").fetchone()["business_id"] == a
    fuzzy.unmerge(conn, workspace_id, log_id)
    assert [r["business_id"] for r in conn.execute("SELECT business_id FROM business_registrations")] == [b]


def test_a_dissolved_company_at_the_exact_postcode_is_a_closed_signal(conn, workspace_id, uk_search, monkeypatch):
    """Live (Leeds florists): "Gt Flowers Limited" on Foursquare, same name and postcode as a dissolved company."""
    from leadforge import signals
    from leadforge.jobs.registry_jobs import queue_lookup

    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "k")
    monkeypatch.setattr(ch, "DEFAULT_TRANSPORT", _api([], search=[item("BLOOM & WILD FLOWERS LTD", "500", "LS1 6DT", status="dissolved")],
                                                       profile={"company_name": "BLOOM & WILD FLOWERS LTD", "company_status": "dissolved",
                                                                "date_of_creation": "2012-05-01", "date_of_cessation": "2021-02-09"}))
    bid = _lead(conn, workspace_id, uk_search["id"])
    queue_lookup(conn, workspace_id, uk_search, bid)
    _run_registry_jobs(conn)
    row = conn.execute("SELECT outcome, ceased_on::text, company_status FROM business_registrations WHERE business_id = %s", (bid,)).fetchone()
    assert (row["outcome"], row["ceased_on"], row["company_status"]) == ("dissolved", "2021-02-09", "dissolved")
    sig = signals.for_business(conn, bid)
    assert [(s["kind"], s["source"]) for s in sig] == [("closed", "companies_house")] and sig[0]["summary"] == (
        "BLOOM & WILD FLOWERS LTD at this postcode was dissolved on 9 February 2021: the listing may be out of date")
