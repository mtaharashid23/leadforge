"""Overpass API query building, fetching and parsing (spec §4)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from leadforge.common.http import USER_AGENT, Blocked
from leadforge.common.models import SourceRecord

ENDPOINT = "https://overpass-api.de/api/interpreter"
TIMEOUT_S = 60
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"

_REGEX_META = re.compile(r"([" + chr(92)*2 + r".^$*+?()\[\]{}|])")
_CATEGORY_KEYS = ("amenity", "shop", "office", "craft", "healthcare", "leisure", "tourism")


def _ql_string(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _regex_escape(s: str) -> str:
    return _REGEX_META.sub(lambda m: chr(92) + m.group(1), s)


def build_query(keywords: list[str], tags: list[tuple[str, str]],
                lat: float, lng: float, radius_m: int | float) -> str:
    around = f"(around:{radius_m:g},{lat},{lng})"
    parts: list[str] = []
    for key, value in tags:
        parts.append(f'  nwr["{_ql_string(key)}"="{_ql_string(value)}"]{around};')
    words = [k.strip() for k in keywords if k and k.strip()]
    if words:
        rx = "|".join(_regex_escape(w) for w in words)
        parts.append(f'  nwr["name"~"{_ql_string(rx)}",i]{around};')
    body = "\n".join(parts)
    return f"[out:json][timeout:{TIMEOUT_S}];\n(\n{body}\n);\nout center tags;"


def _first(tags: dict[str, str], *keys: str) -> str | None:
    for k in keys:
        v = (tags.get(k) or "").strip()
        if v:
            return v
    return None


def _address(tags: dict[str, str]) -> str | None:
    if tags.get("addr:full"):
        return tags["addr:full"].strip() or None
    street = " ".join(p for p in (tags.get("addr:housenumber"), tags.get("addr:street")) if p)
    parts = [street, tags.get("addr:suburb"), tags.get("addr:city"), tags.get("addr:postcode")]
    joined = ", ".join(p.strip() for p in parts if p and p.strip())
    return joined or None


def parse(data: dict[str, Any]) -> list[SourceRecord]:
    records: list[SourceRecord] = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        center = el.get("center") or {}
        lat = el.get("lat", center.get("lat"))
        lng = el.get("lon", center.get("lon"))
        categories = [tags[k] for k in _CATEGORY_KEYS if tags.get(k)]
        records.append(SourceRecord(
            source="osm",
            source_id=f"{el['type']}/{el['id']}",
            name=name,
            categories=categories,
            address=_address(tags),
            lat=lat,
            lng=lng,
            phone_raw=_first(tags, "phone", "contact:phone"),
            website=_first(tags, "website", "contact:website", "url"),
            email=_first(tags, "email", "contact:email"),
            extra={"attribution": ATTRIBUTION, "osm_type": el["type"], "osm_id": el["id"],
                   "opening_hours": tags.get("opening_hours")},
            raw=el,
        ))
    return records


# Public Overpass instances, tried in order. Each is a separate volunteer server: we move to the next
# only when one is overloaded or down (timeouts / 5xx), never to dodge a 429 rate limit.
ENDPOINTS = (
    ENDPOINT,
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)


def fetch(query: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    last_error = "no endpoint tried"
    with httpx.Client(timeout=httpx.Timeout(TIMEOUT_S + 30, connect=10), headers={"User-Agent": USER_AGENT},
                      transport=transport) as client:
        for endpoint in ENDPOINTS:
            try:
                resp = client.post(endpoint, data={"data": query})
            except httpx.TransportError as exc:  # timeout, connection refused, ...
                last_error = f"{endpoint}: {type(exc).__name__}"
                continue
            if resp.status_code == 429:
                raise Blocked(f"overpass rate limit at {endpoint}")  # slow down; don't hop servers
            if resp.status_code >= 500:
                last_error = f"{endpoint}: HTTP {resp.status_code}"
                continue
            resp.raise_for_status()
            data = resp.json()
            remark = str(data.get("remark") or "")
            # Overpass can answer 200 with a "remark" and zero elements when the query died
            # (timeout, out of memory, rate limited). That is a failure, not "no businesses".
            if re.search(r"runtime error|timed out|out of memory|rate_limited|too many", remark, re.I):
                last_error = f"{endpoint}: {remark[:120]}"
                continue
            return data
    raise Blocked(f"all Overpass endpoints unavailable ({last_error})")
