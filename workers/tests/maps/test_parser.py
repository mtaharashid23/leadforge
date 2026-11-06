"""Parser tests against two real `/search?tbm=map` captures (2026-11-06, logged out).

Note: neither capture carries a review count at the documented `[4][8]` path (the listing's
`[4]` holds only the rating at `[4][7]`), so review_count is None for these fixtures; the
fallback paths are covered with synthetic edits below.
"""

from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path

import pytest

from leadforge.common.models import SourceRecord
from leadforge.connectors.maps.parser import PARSER_VERSION, parse_search_response

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "maps"
PREFIX = ")]}'\n"


def load(name: str) -> str:
    with gzip.open(FIXTURES / name, "rt", encoding="utf-8") as fh:
        return fh.read()


def load_json(name: str) -> list:
    body = load(name)
    assert body.startswith(PREFIX)
    return json.loads(body[len(PREFIX):])


def dump(d: list) -> str:
    return PREFIX + json.dumps(d)


@pytest.fixture(scope="module")
def karachi() -> list[SourceRecord]:
    return parse_search_response(load("search_dentist_karachi.json.gz"))


@pytest.fixture(scope="module")
def dallas() -> list[SourceRecord]:
    return parse_search_response(load("search_embroidery_dallas.json.gz"))


def test_parser_version():
    assert PARSER_VERSION == "maps-2026-11"


def test_parses_core_fields_from_fixture(karachi, dallas):
    assert len(karachi) == 20
    assert len(dallas) == 20

    zia = karachi[0]
    assert zia.source == "google_maps"
    assert zia.source_id == "0x3eb33dd977094077:0xf991a85dab6d0f0f"
    assert zia.name == "Zia Dental Care & Aesthetics"
    assert zia.phone_raw == "+92 300 2278864"
    assert zia.extra["phone_display"] == "+92 300 2278864"
    assert zia.website == "https://ziadentalcare.pk/"
    assert zia.rating == 4.9
    assert zia.review_count is None
    assert zia.lat == pytest.approx(24.839293)
    assert zia.lng == pytest.approx(67.032538)
    assert zia.categories[0] == "Dental clinic"
    assert len(zia.categories) == 9
    assert "Orthodontist" in zia.categories
    assert zia.address == "Service, G6, Mehran Excellency Apartment Khayaban-e-Iqbal, Road, Bath Island, Karachi, 75600, Pakistan"
    assert zia.email is None
    assert zia.extra["data_id"] == "0x3eb33dd977094077:0xf991a85dab6d0f0f"
    assert zia.extra["place_id"] == "ChIJd0AJd9k9sz4RDw9tq12okfk"
    assert zia.extra["cid"] == "17983339907328577295"
    assert zia.extra["hours"] is not None
    assert "plus_code" in zia.extra
    assert zia.raw is not None

    # A listing without a website, with a landline.
    khan = karachi[5]
    assert khan.name == "Khan's and Fazal Dental Clinic"
    assert khan.website is None
    assert khan.phone_raw == "+92 21 35822449"
    assert khan.rating == 4.4

    qs = dallas[0]
    assert qs.source_id == "0x864e9bff76b4e447:0x3730866c8f5e09d2"
    assert qs.name == "Quality Stitch"
    assert qs.phone_raw == "+1 972-247-6211"
    assert qs.extra["phone_display"] == "(972) 247-6211"
    assert qs.website == "http://qualitystitchdallas.com/"
    assert qs.rating == 4.2
    assert qs.lat == pytest.approx(32.8015445)
    assert qs.lng == pytest.approx(-96.8372353)
    assert qs.categories == ["Embroidery shop"]
    assert qs.address == "2412 Converse St, Dallas, TX 75207"
    assert qs.extra["place_id"] == "ChIJR-S0dv-bToYR0glej2yGMDc"

    # No rating block at all -> None, not a crash.
    lew = dallas[3]
    assert lew.name == "Lew Lew Embroidery"
    assert lew.rating is None
    assert lew.website == "https://www.instagram.com/lewlewembroidery/"

    # No phone at all.
    rhode = dallas[9]
    assert rhode.name == "Rhode and Sons"
    assert rhode.phone_raw is None

    ids = [r.source_id for r in karachi + dallas]
    assert len(ids) == len(set(ids))


def test_skips_ad_entries():
    d = load_json("search_embroidery_dallas.json.gz")
    first = d[64][0]
    ad = [None] * max(6, len(first))
    ad[5] = [None] * 15 + [copy.deepcopy(first[1])]  # ad payload: e[1] null, place array at e[5][15]
    d[64].insert(0, ad)
    d[64].insert(5, list(ad))
    records = parse_search_response(dump(d))
    assert len(records) == 20
    assert records[0].name == "Quality Stitch"


def test_missing_paths_yield_none():
    d = load_json("search_dentist_karachi.json.gz")
    p = d[64][0][1]
    p[178] = None                     # phone block gone
    p[7] = ["not a url"]              # website fails its validator
    p[4] = None                       # rating block gone
    p[9] = [None, None, "x", 999.0]   # coordinates fail validation
    p[13] = "Dental clinic"           # categories not a list
    p[203] = None
    del d[64][1][1][100:]             # truncated entry (layout drift): no index errors allowed
    records = parse_search_response(dump(d))
    zia = records[0]
    assert zia.name == "Zia Dental Care & Aesthetics"
    assert zia.source_id == "0x3eb33dd977094077:0xf991a85dab6d0f0f"
    assert zia.phone_raw is None
    assert zia.website is None
    assert zia.rating is None
    assert zia.lat is None and zia.lng is None
    assert zia.categories == []
    assert zia.extra["hours"] is None
    # The truncated entry still yields its name, id and early fields.
    saad = records[1]
    assert saad.name.startswith("Dr Saad Irfan")
    assert saad.source_id == "0x3eb33d0dfa49a071:0xdbccfb13c03cb6d7"
    assert saad.phone_raw is None     # [178] was cut off
    assert saad.rating == 5
    assert saad.extra["place_id"] == "ChIJcaBJ-g09sz4R17Y8wBP7zNs"  # [78] survives the cut


def test_fallback_paths():
    d = load_json("search_embroidery_dallas.json.gz")
    p = d[64][0][1]
    p[4] = [None, None, None, [None, "1,341 reviews"], None, None, None, 4.2]  # count only as text
    p[39] = None                      # address-only slot missing -> [18] minus the name prefix
    p[7] = ["/url?q=https://example-shop.com/&opi=1", "example-shop.com"]
    p[178] = [["(972) 247-6211", None, None, "+19722476211"]]
    rec = parse_search_response(dump(d))[0]
    assert rec.review_count == 1341
    assert rec.address == "2412 Converse St, Dallas, TX 75207"
    assert rec.website == "https://example-shop.com/"
    assert rec.phone_raw == "+19722476211"

    p[4] = [None, None, None, None, None, None, None, 4.2, 57]
    assert parse_search_response(dump(d))[0].review_count == 57


def test_ids_recovered_by_tree_scan_when_primary_slots_drift():
    d = load_json("search_embroidery_dallas.json.gz")
    p = d[64][0][1]
    p[10] = None
    p[78] = None   # both id slots empty, but [227][0] still holds them
    rec = parse_search_response(dump(d))[0]
    assert rec.source_id == "0x864e9bff76b4e447:0x3730866c8f5e09d2"
    assert rec.extra["place_id"] == "ChIJR-S0dv-bToYR0glej2yGMDc"


def _blank(tree: list, value: str) -> None:
    for i, v in enumerate(tree):
        if v == value:
            tree[i] = None
        elif isinstance(v, list):
            _blank(v, value)


def test_entry_without_data_id_falls_back_to_place_id_and_unnamed_is_skipped():
    d = load_json("search_embroidery_dallas.json.gz")
    p0 = d[64][0][1]
    _blank(p0, "0x864e9bff76b4e447:0x3730866c8f5e09d2")  # no data id anywhere; place_id at [78] remains
    d[64][1][1][11] = None  # unnamed -> skipped
    records = parse_search_response(dump(d))
    assert records[0].source_id == "ChIJR-S0dv-bToYR0glej2yGMDc"
    assert records[0].extra["cid"] is None
    assert len(records) == 19


def test_bad_bodies_return_empty():
    assert parse_search_response("") == []
    assert parse_search_response(")]}'\nnot json") == []
    assert parse_search_response(PREFIX + json.dumps([None] * 10)) == []
    assert parse_search_response(PREFIX + json.dumps([None] * 65)) == []


def test_legacy_wrapped_body():
    d = load_json("search_embroidery_dallas.json.gz")
    wrapped = json.dumps({"c": 0, "d": dump(d)}) + '/*""*/'
    assert len(parse_search_response(wrapped)) == 20


def test_place_preview_fixture_parses_details_without_review_count():
    """Real /maps/preview/place capture (2026-11): same layout as a listing, at d[6]."""
    import gzip
    from pathlib import Path

    from leadforge.connectors.maps.engine import _place_array
    from leadforge.connectors.maps.parser import decode_body, parse_place

    body = gzip.open(Path(__file__).parent.parent / "fixtures" / "maps" / "place_preview.json.gz", "rt", encoding="utf-8").read()
    rec = parse_place(_place_array(decode_body(body)))
    assert rec is not None and rec.name == "Altamash Dental Clinic"
    assert rec.rating == 4.2 and rec.phone_raw and rec.website and rec.extra["hours"]
    assert rec.review_count is None  # Google's limited view hides it; we never dig it out
    assert _place_array(None) is None and _place_array([1, 2]) is None
