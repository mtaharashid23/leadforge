"""Overpass API query building, fetching and parsing (spec §4)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from leadforge.common.http import USER_AGENT, Blocked
from leadforge.common.models import SourceRecord
from leadforge.connectors.osm import regions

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
                   "opening_hours": tags.get("opening_hours"),
                   "start_date": tags.get("start_date") or tags.get("opening_date")},
            raw=el,
        ))
    return records


# Public Overpass instances, tried after our own server. Each is a separate volunteer server: we move to
# the next only when one is overloaded or down (timeouts / 5xx), never to dodge a 429 rate limit.
PUBLIC_ENDPOINTS = (
    ENDPOINT,
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
ENDPOINTS = PUBLIC_ENDPOINTS  # kept for callers/tests that refer to the public list

COOLDOWN_MIN_S = 30
COOLDOWN_MAX_S = 300
CACHE_FRESH_DAYS = 7
CACHE_STALE_DAYS = 30
OWN_TIMEOUT_S = 75  # our server answers fast or not at all; keep the worst case inside the job lease
# One attempt stops trying further public mirrors once this much time has gone; the job retries later
# (with backoff) instead of holding the worker for minutes while every mirror times out.
PUBLIC_ATTEMPT_BUDGET_S = 150

# endpoint -> (cooldown until (monotonic s), last cooldown length). Per worker process.
_cooldown: dict[str, tuple[float, float]] = {}


def endpoints(lat: float | None = None, lng: float | None = None) -> list[str]:
    """Our own Overpass first (OVERPASS_URL) when it covers the point, then the public mirrors unless
    OVERPASS_PUBLIC=0. Outside every loaded region our server would wrongly answer "nothing here"."""
    own = (os.environ.get("OVERPASS_URL") or "").strip()
    if own and not regions.own_server_covers(lat, lng):
        own = ""
    public = [] if os.environ.get("OVERPASS_PUBLIC", "1") == "0" else list(PUBLIC_ENDPOINTS)
    return ([own] if own else []) + [e for e in public if e != own]


def _cool(endpoint: str, retry_after: str | None, now: float) -> None:
    prev = _cooldown.get(endpoint, (0.0, 0.0))[1]
    try:
        wait = float(retry_after) if retry_after else min(COOLDOWN_MAX_S, max(COOLDOWN_MIN_S, prev * 2))
    except ValueError:
        wait = min(COOLDOWN_MAX_S, max(COOLDOWN_MIN_S, prev * 2))
    wait = min(max(wait, COOLDOWN_MIN_S), COOLDOWN_MAX_S)
    _cooldown[endpoint] = (now + wait, wait)


def reset_cooldowns() -> None:
    _cooldown.clear()


def _query_hash(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


def cached(conn, query: str, max_age_days: int) -> dict[str, Any] | None:
    if conn is None:
        return None
    row = conn.execute(
        "SELECT body FROM overpass_cache WHERE query_hash = %s AND fetched_at > now() - make_interval(days => %s)",
        (_query_hash(query), max_age_days),
    ).fetchone()
    return row["body"] if row else None


def _store(conn, query: str, endpoint: str, data: dict[str, Any]) -> None:
    if conn is None:
        return
    conn.execute(
        """INSERT INTO overpass_cache (query_hash, body, endpoint, elements, fetched_at) VALUES (%s, %s, %s, %s, now())
           ON CONFLICT (query_hash) DO UPDATE SET body = EXCLUDED.body, endpoint = EXCLUDED.endpoint,
               elements = EXCLUDED.elements, fetched_at = now()""",
        (_query_hash(query), json.dumps(data), endpoint, len(data.get("elements", []))),
    )


def fetch(query: str, transport: httpx.BaseTransport | None = None, *, conn=None,
          on_attempt: Callable[[], None] | None = None, monotonic: Callable[[], float] = time.monotonic,
          lat: float | None = None, lng: float | None = None) -> dict[str, Any]:
    """Answer from the 7-day cache, else ask each endpoint in turn (skipping ones cooling down).
    If every endpoint fails, serve a cached answer up to 30 days old, else raise Blocked."""
    hit = cached(conn, query, CACHE_FRESH_DAYS)
    if hit is not None:
        return hit
    last_error = "no endpoint available"
    own = (os.environ.get("OVERPASS_URL") or "").strip()
    started = monotonic()
    with httpx.Client(headers={"User-Agent": USER_AGENT}, transport=transport) as client:
        for endpoint in endpoints(lat, lng):
            if endpoint != own and monotonic() - started >= PUBLIC_ATTEMPT_BUDGET_S:
                last_error += "; time budget spent"
                break
            until = _cooldown.get(endpoint, (0.0, 0.0))[0]
            if until > monotonic():
                last_error = f"{endpoint}: cooling down"
                continue
            if on_attempt:
                on_attempt()  # keep the job lease alive across slow endpoints
            timeout = OWN_TIMEOUT_S if endpoint == own else TIMEOUT_S + 30
            try:
                resp = client.post(endpoint, data={"data": query}, timeout=httpx.Timeout(timeout, connect=5 if endpoint == own else 10))
            except httpx.TransportError as exc:  # timeout, connection refused, ...
                last_error = f"{endpoint}: {type(exc).__name__}"
                _cool(endpoint, None, monotonic())
                continue
            if resp.status_code == 429:
                _cool(endpoint, resp.headers.get("retry-after"), monotonic())
                raise Blocked(f"overpass rate limit at {endpoint}")  # slow down; don't hop servers
            if resp.status_code >= 500:
                last_error = f"{endpoint}: HTTP {resp.status_code}"
                _cool(endpoint, resp.headers.get("retry-after"), monotonic())
                continue
            resp.raise_for_status()
            data = resp.json()
            remark = str(data.get("remark") or "")
            # Overpass can answer 200 with a "remark" and zero elements when the query died
            # (timeout, out of memory, rate limited). That is a failure, not "no businesses".
            if re.search(r"runtime error|timed out|out of memory|rate_limited|too many", remark, re.I):
                last_error = f"{endpoint}: {remark[:120]}"
                _cool(endpoint, None, monotonic())
                continue
            _cooldown.pop(endpoint, None)
            _store(conn, query, endpoint, data)
            return data
    stale = cached(conn, query, CACHE_STALE_DAYS)
    if stale is not None:
        return stale
    raise Blocked(f"all Overpass endpoints unavailable ({last_error})")
