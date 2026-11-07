"""Is the website still the business's own? Gate check (2026-11-07): thefikacafe.co.uk and
lavendercoffeeshop.co.uk now redirect to casino sites, accountsdirect.biz and track4solutions.com were
re-registered as spam/gambling sites; LeadForge called them "new websites" and read "reviews" off them."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from leadforge.enrich import ownership
from leadforge.enrich.crawl import CrawlResult, HomePage
from leadforge.enrich.extract import extract

NOW = datetime(2026, 11, 7, tzinfo=timezone.utc)
FIKA = {"name": "Fika Cafe", "website": "https://thefikacafe.co.uk/", "domain": "thefikacafe.co.uk", "phone_e164": "+441179000000",
        "provenance": {"phone_e164": {"source": "fsq"}}}


def _result(html, final="https://thefikacafe.co.uk/"):
    r = CrawlResult(status="ok", final_url=final, pages=[final])
    r.home = HomePage(html=html, headers={}, cookies=set(), ttfb_ms=50, page_bytes=len(html))
    r.extracted = extract(html, final, "GB")
    return r


CASINO = "<title>Best online slots 2026</title><p>Play now and win big. 188799 reviews.</p>"


def test_a_redirect_to_an_unrelated_site_is_not_theirs():
    reason = ownership.unrelated_reason(_result(CASINO, "https://slot-gacor.example/"), FIKA, None, NOW)
    assert reason and "slot-gacor.example" in reason


def test_a_recently_re_registered_domain_with_unrelated_content_is_not_theirs():
    fresh = NOW - timedelta(days=60)
    assert "registered again" in ownership.unrelated_reason(_result(CASINO), FIKA, fresh, NOW)


def test_rebrands_new_sites_and_old_sites_stay_theirs():
    fresh = NOW - timedelta(days=60)
    own = "<title>Fika – coffee &amp; cake in Clifton</title><p>Open daily</p>"
    assert ownership.unrelated_reason(_result(own, "https://fika-bristol.example/"), FIKA, None, NOW) is None  # rebrand
    assert ownership.unrelated_reason(_result(own), FIKA, fresh, NOW) is None  # a genuinely new website
    assert ownership.unrelated_reason(_result(CASINO), FIKA, NOW - timedelta(days=900), NOW) is None  # old domain: not judged
    phone_only = "<p>Call 0117 900 0000</p>"
    assert ownership.unrelated_reason(_result(phone_only, "https://other.example/"), FIKA, None, NOW) is None


def test_name_words_skip_generic_and_legal_words():
    assert ownership.name_words("The Fika Cafe Ltd") == {"fika"}
    assert ownership.name_words("Coffee Shop") == set()  # nothing to check: benefit of the doubt
    assert not ownership.mentions_business("<p>a place to relax</p>", "Ace Bakery", None, set())  # "ace" inside "place"


def test_enrich_forgets_everything_it_took_from_a_site_that_is_no_longer_theirs(conn, workspace_id, monkeypatch):
    from leadforge import signals
    from leadforge.jobs import enrich_site as es
    from leadforge.runner.main import run_once

    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps({"keywords": ["cafe"], "lat": 51.45, "lng": -2.61, "radius_km": 2, "country": "GB"}))).fetchone()["id"]
    prov = {"email": {"source": "website", "at": "2026-01-01"}, "phone_e164": {"source": "google_maps", "at": "2026-01-01"}}
    bid = conn.execute("""INSERT INTO businesses (workspace_id, stable_id, name, name_norm, website, domain, email, phone_e164, provenance,
                                                  enrich_status, created_at, updated_at)
                          VALUES (%s, 'b_fika', 'Fika Cafe', 'fika cafe', 'https://thefikacafe.co.uk/', 'thefikacafe.co.uk',
                                  'hello@thefikacafe.co.uk', '+441179000000', %s, 'done', now(), now()) RETURNING id""",
                       (workspace_id, json.dumps(prov))).fetchone()["id"]
    conn.execute("INSERT INTO search_business (search_id, business_id) VALUES (%s, %s)", (sid, bid))
    conn.execute("INSERT INTO business_contacts (business_id, kind, value, source, checked_at) VALUES (%s,'email','hello@thefikacafe.co.uk','website',now())", (bid,))
    signals.record(conn, workspace_id, bid, "reviews", "site", key="site", summary="4.9★ from 188799 reviews on its website")
    signals.record(conn, workspace_id, bid, "new_listing", "fsq", key="fsq", summary="Listed on Foursquare in March 2026")

    monkeypatch.setattr(es, "crawl_site", lambda url, region: _result(CASINO, "https://slot-gacor.example/"))
    monkeypatch.setattr(es.audit, "tls_info", lambda host: None)
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'enrich.site',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid, "business_id": bid})))
    run_once(conn, "w1")

    b = conn.execute("SELECT enrich_status, enrich_note, email, phone_e164, tech FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert (b["enrich_status"], b["enrich_note"], b["email"]) == ("skipped", "unrelated_site", None)
    assert b["phone_e164"] == "+441179000000"  # from Google, not from the website: kept
    assert conn.execute("SELECT count(*) AS n FROM business_contacts WHERE business_id=%s", (bid,)).fetchone()["n"] == 0
    assert [(s["kind"], s["source"]) for s in signals.for_business(conn, bid)] == [("new_listing", "fsq")]  # not from the site


def test_a_phone_taken_from_the_same_site_proves_nothing():
    """Live: an earlier crawl had stored the casino's Indonesian number as Fika Cafe's phone."""
    casino = CASINO + "<p>WhatsApp +62 812 5687 3547</p>"
    taken = {**FIKA, "phone_e164": "+6281256873547", "provenance": {"phone_e164": {"source": "website"}}}
    assert ownership.unrelated_reason(_result(casino, "https://waihipizza.example/"), taken, None, NOW)
    from_maps = {**taken, "provenance": {"phone_e164": {"source": "google_maps"}}}
    assert ownership.unrelated_reason(_result(casino, "https://waihipizza.example/"), from_maps, None, NOW) is None


def test_a_new_website_must_prove_it_is_theirs():
    """Third gate pass: new_domain only when the crawl reached the site and it names the business."""
    own = "<title>Fika – coffee &amp; cake in Clifton</title>"
    assert ownership.proves_business(_result(own), FIKA)
    assert not ownership.proves_business(_result("<title>Domain for sale</title>"), FIKA)
    down = CrawlResult(status="unreachable", final_url=None, pages=[])
    assert not ownership.proves_business(down, FIKA)
    generic = {**FIKA, "name": "Coffee Shop"}  # nothing distinctive: only the (non-website) phone can prove it
    assert not ownership.proves_business(_result(own), generic)
    assert ownership.proves_business(_result(own + "<p>0117 900 0000</p>"), generic)
