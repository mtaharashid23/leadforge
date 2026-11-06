import json
from pathlib import Path

import httpx
import pytest

from leadforge.common.http import USER_AGENT, Blocked
from leadforge.connectors.osm import overpass, tags

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "osm"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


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
