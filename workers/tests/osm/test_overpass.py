import json
from pathlib import Path

import httpx
import pytest

from leadforge.common.http import USER_AGENT, Blocked
from leadforge.connectors.osm import overpass, tags

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "osm"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_tags_in_many_languages_and_word_fallback():
    dentist = ("amenity", "dentist")
    for kw in ["Zahnarzt", "dentista", "طبيب أسنان", "ڈینٹسٹ", "dental clinic"]:
        assert dentist in tags.tags_for([kw]), kw
    assert ("shop", "hairdresser") in tags.tags_for(["beauty salon"]) and ("shop", "beauty") in tags.tags_for(["beauty salon"])
    assert ("amenity", "bank") in tags.tags_for(["بنك"])
    assert tags.tags_for(["quantum computing consultancy"]) == []
    assert tags.tags_for(["real estate agency"]) == [("office", "estate_agent")]


def test_tags_for_presets_and_unknown():
    assert ("amenity", "dentist") in tags.tags_for(["Dentist"])
    got = tags.tags_for(["restaurant", "cafe"])
    assert ("amenity", "restaurant") in got and ("amenity", "cafe") in got
    assert len(got) == len(set(got))
    assert tags.tags_for(["quantum plumbing"]) == []
    assert len(tags.PRESETS) >= 15


def test_build_query_escapes_regex_and_includes_tags():
    q = overpass.build_query(['c++ "shop"', "a.b"], [("amenity", "dentist")], 24.86, 67.01, 1500)
    assert q.startswith("[out:json][timeout:60];")
    assert q.rstrip().endswith("out center tags;")
    assert 'nwr["amenity"="dentist"](around:1500,24.86,67.01);' in q
    assert 'nwr["name"~"' in q and ',i]' in q
    assert 'c' + chr(92)*2 + '+' + chr(92)*2 + '+' in q          # regex-escaped, then quote-escaped backslashes
    assert chr(92) + '"shop' + chr(92) + '"' in q          # double quotes escaped
    assert 'a' + chr(92)*2 + '.b' in q


def test_parse_node_way_and_contact_tags():
    recs = {r.source_id: r for r in overpass.parse(load("dentists.json"))}
    n = recs["node/123456"]
    assert n.source == "osm" and n.name == "Smile Dental Clinic"
    assert n.lat == 24.8612 and n.lng == 67.0123
    assert n.phone_raw == "+92 21 3456 7890"
    assert n.website == "https://smiledental.example.pk"
    assert n.email == "info@smiledental.example.pk"
    assert n.address == "12 Tariq Road, PECHS, Karachi, 75400"
    assert "dentist" in n.categories
    assert "ODbL" in n.extra["attribution"]
    w = recs["way/987654"]
    assert (w.lat, w.lng) == (24.8650, 67.0200)
    assert w.phone_raw == "+92 300 1234567"
    assert w.website == "https://citycare.example.pk"
    assert w.email == "hello@citycare.example.pk"
    assert recs["relation/42"].website == "http://pearl.example.pk"


def test_parse_skips_unnamed():
    ids = [r.source_id for r in overpass.parse(load("dentists.json"))]
    assert "node/555" not in ids and len(ids) == 3


@pytest.mark.parametrize("status", [429, 504])
def test_fetch_429_raises_blocked(status):
    def handler(request):
        return httpx.Response(status)

    with pytest.raises(Blocked):
        overpass.fetch("[out:json];", transport=httpx.MockTransport(handler))


def test_fetch_ok_sends_ua_and_query():
    seen = {}

    def handler(request):
        seen["ua"] = request.headers["user-agent"]
        seen["body"] = request.content.decode()
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"elements": []})

    assert overpass.fetch("[out:json];x", transport=httpx.MockTransport(handler)) == {"elements": []}
    assert seen["ua"] == USER_AGENT and "data=" in seen["body"]
    assert seen["url"] == "https://overpass-api.de/api/interpreter"



def test_fetch_falls_back_to_next_endpoint_on_server_error():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(502)
        return httpx.Response(200, json={"elements": [1]})

    assert overpass.fetch("[out:json];", transport=httpx.MockTransport(handler)) == {"elements": [1]}
    assert calls[0] == overpass.ENDPOINTS[0] and calls[1] == overpass.ENDPOINTS[1]


def test_fetch_all_endpoints_down_raises_blocked():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(Blocked):
        overpass.fetch("[out:json];", transport=httpx.MockTransport(handler))



def test_fetch_treats_200_with_runtime_error_remark_as_failure():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(200, json={"elements": [], "remark": "runtime error: Query timed out in \"query\" at line 1 after 61 seconds."})
        return httpx.Response(200, json={"elements": [{"id": 1}]})

    assert overpass.fetch("[out:json];", transport=httpx.MockTransport(handler)) == {"elements": [{"id": 1}]}
    assert len(calls) == 2


# --- own server first, cooldowns, cache (Phase 2 plan Task 7) ----------------------------------

OWN = "http://overpass/api/interpreter"


def test_own_server_is_tried_first(monkeypatch):
    monkeypatch.setenv("OVERPASS_URL", OWN)
    hits = []

    def handler(request):
        hits.append(str(request.url))
        return httpx.Response(200, json={"elements": [{"id": 9}]})

    assert overpass.fetch("[out:json];own", transport=httpx.MockTransport(handler)) == {"elements": [{"id": 9}]}
    assert hits == [OWN]
    monkeypatch.setenv("OVERPASS_PUBLIC", "0")
    assert overpass.endpoints() == [OWN]


def test_failed_endpoint_cools_down_and_is_skipped(monkeypatch):
    monkeypatch.setenv("OVERPASS_URL", OWN)
    clock = [1000.0]
    hits = []

    def handler(request):
        hits.append(str(request.url))
        if str(request.url) == OWN:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"elements": []})

    t = httpx.MockTransport(handler)
    overpass.fetch("[out:json];a", transport=t, monotonic=lambda: clock[0])
    overpass.fetch("[out:json];b", transport=t, monotonic=lambda: clock[0] + 10)  # own still cooling down (30 s)
    overpass.fetch("[out:json];c", transport=t, monotonic=lambda: clock[0] + 31)  # cooled down: tried again
    assert hits.count(OWN) == 2 and len(hits) == 5


def test_retry_after_sets_cooldown_and_429_still_blocks():
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(429, headers={"retry-after": "120"})

    with pytest.raises(Blocked):
        overpass.fetch("[out:json];", transport=httpx.MockTransport(handler), monotonic=lambda: 0.0)
    assert urls == [overpass.PUBLIC_ENDPOINTS[0]]  # never hops to another server to dodge a rate limit
    assert overpass._cooldown[overpass.PUBLIC_ENDPOINTS[0]][1] == 120
    with pytest.raises(Blocked):
        overpass.fetch("[out:json];", transport=httpx.MockTransport(handler), monotonic=lambda: 100.0)
    assert urls[1] == overpass.PUBLIC_ENDPOINTS[1]  # the rate-limited server is left alone for its Retry-After


def test_heartbeat_called_before_each_attempt():
    beats = []

    def handler(request):
        return httpx.Response(503)

    with pytest.raises(Blocked):
        overpass.fetch("[out:json];", transport=httpx.MockTransport(handler), on_attempt=lambda: beats.append(1))
    assert len(beats) == len(overpass.PUBLIC_ENDPOINTS)


def test_cache_answers_without_network_and_stale_cache_survives_outage(conn):
    def ok(request):
        return httpx.Response(200, json={"elements": [{"id": 1}]})

    def down(request):
        return httpx.Response(503)

    q = "[out:json];cached"
    assert overpass.fetch(q, transport=httpx.MockTransport(ok), conn=conn) == {"elements": [{"id": 1}]}

    def boom(request):  # pragma: no cover - must not be called on a fresh cache hit
        raise AssertionError("network used despite fresh cache")

    assert overpass.fetch(q, transport=httpx.MockTransport(boom), conn=conn) == {"elements": [{"id": 1}]}
    conn.execute("UPDATE overpass_cache SET fetched_at = now() - interval '10 days'")
    overpass.reset_cooldowns()
    assert overpass.fetch(q, transport=httpx.MockTransport(down), conn=conn) == {"elements": [{"id": 1}]}  # stale but served
    conn.execute("UPDATE overpass_cache SET fetched_at = now() - interval '40 days'")
    overpass.reset_cooldowns()
    with pytest.raises(Blocked):
        overpass.fetch(q, transport=httpx.MockTransport(down), conn=conn)


# --- region-aware routing (own server only where its extract covers) ------------------------

def test_poly_parsing_and_point_in_polygon_with_hole():
    from leadforge.connectors.osm import regions

    rings = regions.parse_poly((Path(__file__).parent.parent / "fixtures" / "osm" / "square.poly").read_text())
    assert len(rings) == 2 and rings[1][1] is True
    assert regions.in_poly(70.2, 24.2, rings)        # inside
    assert not regions.in_poly(70.5, 24.5, rings)    # in the hole
    assert not regions.in_poly(72.0, 24.5, rings)    # outside


def test_own_server_skipped_outside_loaded_regions(tmp_path, monkeypatch):
    import shutil

    from leadforge.connectors.osm import regions

    shutil.copy(Path(__file__).parent.parent / "fixtures" / "osm" / "square.poly", tmp_path / "square.poly")
    (tmp_path / "regions.json").write_text(json.dumps({"regions": [{"id": "test/square", "pbf": "x.pbf", "poly": "square.poly"}]}))
    monkeypatch.setattr(regions, "OSM_DIR", tmp_path)
    regions._loaded.cache_clear()
    monkeypatch.setenv("OVERPASS_URL", OWN)

    assert overpass.endpoints(24.2, 70.2)[0] == OWN
    assert OWN not in overpass.endpoints(51.5, -0.12)  # London: not loaded -> public mirrors only
    assert regions.covering_region(24.2, 70.2) == "test/square"


def test_public_mirrors_share_one_time_budget_per_attempt():
    """Live (search #13, Kansas): three mirrors timing out took ~3.5 min per attempt and held the only
    worker. One attempt now stops trying more mirrors once its budget is spent; the retry comes later."""
    clock = [0.0]
    tried = []

    def handler(request):
        tried.append(str(request.url))
        clock[0] += 95  # each mirror times out after ~90 s
        raise httpx.ReadTimeout("slow", request=request)

    overpass.reset_cooldowns()
    with pytest.raises(Blocked):
        overpass.fetch("[out:json];budget", transport=httpx.MockTransport(handler), monotonic=lambda: clock[0])
    assert len(tried) == 2  # the budget (150 s) is spent after two slow mirrors
