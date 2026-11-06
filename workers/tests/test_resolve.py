import json

import pytest

from leadforge.common.models import SourceRecord
from leadforge.resolve import merge, normalize


@pytest.fixture
def search_id(conn, workspace_id):
    params = {"keywords": ["dentist"], "lat": 24.86, "lng": 67.01, "radius_km": 3, "country": "PK", "sources": ["maps", "osm"]}
    return conn.execute(
        "INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s, 'leads', %s, now(), now()) RETURNING id",
        (workspace_id, json.dumps(params)),
    ).fetchone()["id"]


def maps_rec(**kw):
    base = dict(source="google_maps", source_id="0x3eb33e:0x1a2b", name="Smile Dental Clinic", categories=["Dentist"],
                address="Block 5, Clifton, Karachi", lat=24.8601, lng=67.0102, phone_raw="+92 21 35871234",
                website="https://www.smiledental.pk/contact?x=1", rating=4.7, review_count=None,
                extra={"place_id": "ChIJabc123", "data_id": "0x3eb33e:0x1a2b"})
    base.update(kw)
    return SourceRecord(**base)


def osm_rec(**kw):
    base = dict(source="osm", source_id="node/42", name="Smile Dental", categories=["dentist"], address="Clifton",
                lat=24.8602, lng=67.0101, phone_raw="021 35871234", website=None, email="info@smiledental.pk",
                extra={"attribution": "© OpenStreetMap contributors (ODbL)"})
    base.update(kw)
    return SourceRecord(**base)


def test_normalize_helpers():
    assert normalize.phone_e164("021 35871234", "PK") == "+922135871234"
    assert normalize.phone_e164("garbage", "PK") is None
    assert normalize.domain("https://www.SmileDental.pk/contact") == "smiledental.pk"
    assert normalize.domain("https://facebook.com/smile") is None
    assert normalize.domain("not a url") is None
    assert normalize.name_norm("  Smile   Dental Clinic (Pvt.) Ltd ") == "smile dental clinic"


def test_maps_and_osm_merge_on_phone(conn, workspace_id, search_id):
    a, created_a = merge.upsert_business(conn, workspace_id, search_id, maps_rec(), "PK")
    b, created_b = merge.upsert_business(conn, workspace_id, search_id, osm_rec(), "PK")

    assert created_a and not created_b and a == b
    row = conn.execute("SELECT * FROM businesses WHERE id=%s", (a,)).fetchone()
    assert row["google_data_id"] == "0x3eb33e:0x1a2b" and row["osm_id"] == "node/42"
    assert row["email"] == "info@smiledental.pk"
    assert conn.execute("SELECT count(*) AS n FROM business_sources WHERE business_id=%s", (a,)).fetchone()["n"] == 2
    assert conn.execute("SELECT count(*) AS n FROM search_business WHERE search_id=%s", (search_id,)).fetchone()["n"] == 1


def test_domain_match_merges(conn, workspace_id, search_id):
    a, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(phone_raw=None), "PK")
    b, created = merge.upsert_business(conn, workspace_id, search_id, osm_rec(phone_raw=None, website="http://smiledental.pk"), "PK")
    assert a == b and not created


def test_survivorship_prefers_maps_rating_and_keeps_name(conn, workspace_id, search_id):
    b, _ = merge.upsert_business(conn, workspace_id, search_id, osm_rec(), "PK")
    merge.upsert_business(conn, workspace_id, search_id, maps_rec(), "PK")
    row = conn.execute("SELECT name, rating, phone_e164, website, domain FROM businesses WHERE id=%s", (b,)).fetchone()
    assert row["name"] == "Smile Dental Clinic"  # Maps name wins over OSM
    assert float(row["rating"]) == 4.7
    assert row["phone_e164"] == "+922135871234"
    assert row["domain"] == "smiledental.pk"


def test_provenance_recorded(conn, workspace_id, search_id):
    b, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(), "PK")
    merge.upsert_business(conn, workspace_id, search_id, osm_rec(), "PK")
    prov = conn.execute("SELECT provenance FROM businesses WHERE id=%s", (b,)).fetchone()["provenance"]
    assert prov["rating"]["source"] == "google_maps"
    assert prov["email"]["source"] == "osm"
    assert "at" in prov["name"]


def test_rerun_same_record_is_idempotent(conn, workspace_id, search_id):
    a, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(), "PK")
    b, created = merge.upsert_business(conn, workspace_id, search_id, maps_rec(rating=4.8), "PK")
    assert a == b and not created
    assert conn.execute("SELECT count(*) AS n FROM businesses").fetchone()["n"] == 1


def test_contacts_stored_from_sources(conn, workspace_id, search_id):
    b, _ = merge.upsert_business(conn, workspace_id, search_id, osm_rec(), "PK")
    kinds = {r["kind"]: r["value"] for r in conn.execute("SELECT kind, value FROM business_contacts WHERE business_id=%s", (b,))}
    assert kinds["phone"] == "+922135871234" and kinds["email"] == "info@smiledental.pk"


def test_domain_match_does_not_merge_two_known_google_listings(conn, workspace_id, search_id):
    a, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(phone_raw=None), "PK")
    b, created = merge.upsert_business(conn, workspace_id, search_id, maps_rec(source_id="0x3eb33e:0x9999", phone_raw=None,
                                                                              name="Smile Dental Clinic - DHA"), "PK")
    assert created and a != b


def test_whatsapp_link_as_website_becomes_contact(conn, workspace_id, search_id):
    b, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(website="http://wa.me/+923272757607", phone_raw=None), "PK")
    row = conn.execute("SELECT website, domain, enrich_status, enrich_note FROM businesses WHERE id=%s", (b,)).fetchone()
    assert row == {"website": None, "domain": None, "enrich_status": "skipped", "enrich_note": "no website"}
    wa = conn.execute("SELECT value FROM business_contacts WHERE business_id=%s AND kind='whatsapp'", (b,)).fetchone()
    assert wa["value"] == "+923272757607"


def test_facebook_page_as_website_becomes_social(conn, workspace_id, search_id):
    b, _ = merge.upsert_business(conn, workspace_id, search_id, maps_rec(website="https://www.facebook.com/smiledental"), "PK")
    assert conn.execute("SELECT website FROM businesses WHERE id=%s", (b,)).fetchone()["website"] is None
    assert conn.execute("SELECT label FROM business_contacts WHERE business_id=%s AND kind='social'", (b,)).fetchone()["label"] == "facebook"
