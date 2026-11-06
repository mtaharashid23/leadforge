"""Parse a Google Maps `/search?tbm=map` response body into SourceRecords (spec §5.1-5.2).

Never raises on layout drift: a field whose paths are missing or fail validation becomes None,
and an entry without a name or any id is skipped. Values are only taken from the registered
paths (plus a recursive scan for unmistakable id shapes), never guessed from neighbouring slots.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import parse_qs, urlparse

import phonenumbers

from leadforge.common.models import SourceRecord

from . import paths as P

PARSER_VERSION = "maps-2026-11"

log = logging.getLogger(__name__)

# Process-wide counters (metric `parser.heuristic_hit{field}`); read by health/canary code.
HEURISTIC_HITS: Counter[str] = Counter()

_XSSI = ")]}'"
_DATA_ID = re.compile(r"^0x[0-9a-f]+:0x[0-9a-f]+$")
_PLACE_ID = re.compile(r"^ChIJ[\w-]{20,}$")
_PHONE_CHARS = re.compile(r"^[+\d\s().\-  ]+$")
_PLUS_CODE = re.compile(r"^[23456789CFGHJMPQRVWX]{4,8}\+[23456789CFGHJMPQRVWX]{0,3}\b")
_COUNT_TEXT = re.compile(r"^\s*(\d[\d,.   ]*)")

_MISSING = object()


# --------------------------------------------------------------------------- access helpers

def get_path(arr: Any, path: Iterable[int]) -> Any:
    """Walk nested lists by index; None on any missing index or non-list node."""
    node = arr
    for i in path:
        if not isinstance(node, list) or i >= len(node) or i < -len(node):
            return None
        node = node[i]
    return node


def pluck(p: list, field: str, validate: Callable[[Any], Any]) -> Any:
    """First value along FIELD_PATHS[field] that `validate` accepts (returns non-None for)."""
    for path in P.FIELD_PATHS.get(field, []):
        value = validate(get_path(p, path))
        if value is not None:
            return value
    return None


def scan(tree: Any, validate: Callable[[Any], Any], depth: int = 0) -> Any:
    """Depth-first search for the first leaf the validator accepts (bounded depth)."""
    if depth > 12:
        return None
    if isinstance(tree, list):
        for item in tree:
            found = scan(item, validate, depth + 1)
            if found is not None:
                return found
        return None
    return validate(tree)


# --------------------------------------------------------------------------- validators

def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def v_str(v: Any) -> str | None:
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def v_data_id(v: Any) -> str | None:
    return v if isinstance(v, str) and _DATA_ID.match(v) else None


def v_place_id(v: Any) -> str | None:
    return v if isinstance(v, str) and _PLACE_ID.match(v) else None


def v_phone(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s or not _PHONE_CHARS.match(s):
        return None
    digits = sum(c.isdigit() for c in s)
    if not 6 <= digits <= 15:
        return None
    if s.startswith("+"):
        try:
            if not phonenumbers.is_possible_number(phonenumbers.parse(s, None)):
                return None
        except phonenumbers.NumberParseException:
            return None
    return s


def v_website(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = v.strip()
    if s.startswith("/url?"):
        q = parse_qs(urlparse(s).query).get("q")
        s = q[0] if q else ""
    u = urlparse(s)
    if u.scheme in ("http", "https") and u.netloc and " " not in s:
        return s
    return None


def v_rating(v: Any) -> float | None:
    if _is_num(v) and 0 <= v <= 5:
        return float(v)
    return None


def v_count(v: Any) -> int | None:
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    if isinstance(v, str):
        m = _COUNT_TEXT.match(v)
        if m:
            digits = re.sub(r"\D", "", m.group(1))
            if digits:
                return int(digits)
    return None


def v_categories(v: Any) -> list[str] | None:
    if not isinstance(v, list):
        return None
    cats = [c.strip() for c in v if isinstance(c, str) and c.strip()]
    return cats or None


def v_coords(v: Any) -> tuple[float, float] | None:
    if not isinstance(v, list) or len(v) < 4:
        return None
    lat, lng = v[2], v[3]
    if _is_num(lat) and _is_num(lng) and -90 <= lat <= 90 and -180 <= lng <= 180:
        return float(lat), float(lng)
    return None



def v_plus_code(v: Any) -> str | None:
    return v.strip() if isinstance(v, str) and _PLUS_CODE.match(v.strip()) else None


def v_str_list(v: Any) -> list[str] | None:
    if isinstance(v, list):
        parts = [x.strip() for x in v if isinstance(x, str) and x.strip()]
        return parts or None
    return None


# --------------------------------------------------------------------------- body decoding

def _strip_xssi(body: str) -> str:
    s = body.lstrip()
    if s.startswith(_XSSI):
        s = s[len(_XSSI):]
    return s.strip()


def decode_body(body: str) -> list | None:
    """`)]}'` + JSON array (current), or the legacy `{"c":..,"d":")]}'..."}/*""*/` wrapper."""
    if not isinstance(body, str) or not body.strip():
        return None
    s = _strip_xssi(body)
    if s.endswith('/*""*/'):
        s = s[: -len('/*""*/')].rstrip()
    try:
        data = json.loads(s)
    except ValueError:
        return None
    if isinstance(data, dict) and isinstance(data.get("d"), str):
        return decode_body(data["d"])
    return data if isinstance(data, list) else None


def result_entries(d: list | None) -> list | None:
    """The raw `d[64]` list, or None when the response carries no result list."""
    entries = get_path(d, P.RESULTS_PATH)
    return entries if isinstance(entries, list) else None


# --------------------------------------------------------------------------- record building

def _id_field(p: list, field: str, validate: Callable[[Any], Any]) -> str | None:
    value = pluck(p, field, validate)
    if value is None and field in P.SCANNABLE_FIELDS:
        value = scan(p, validate)
        if value is not None:
            HEURISTIC_HITS[field] += 1
            log.info("parser.heuristic_hit", extra={"field": field})
    return value


def _address(p: list, name: str) -> str | None:
    for path in P.FIELD_PATHS["address"]:
        value = v_str(get_path(p, path))
        if value is None:
            continue
        if path == (18,):
            prefix = f"{name}, "
            if value.startswith(prefix):
                value = value[len(prefix):].strip()
            elif value == name:
                continue
        return value or None
    lines = v_str_list(get_path(p, (2,)))
    return ", ".join(lines) if lines else None


def _phone(p: list) -> str | None:
    candidates = [v_phone(get_path(p, path)) for path in P.FIELD_PATHS["phone"]]
    candidates = [c for c in candidates if c]
    if not candidates:
        return None
    return next((c for c in candidates if c.startswith("+")), candidates[0])


def _cid(data_id: str | None) -> str | None:
    if not data_id:
        return None
    try:
        return str(int(data_id.split(":")[1], 16))
    except (IndexError, ValueError):
        return None


def parse_place(p: list) -> SourceRecord | None:
    """One organic place array -> SourceRecord, or None if it has no name or no id."""
    if not isinstance(p, list):
        return None
    name = pluck(p, "name", v_str)
    data_id = _id_field(p, "data_id", v_data_id)
    place_id = _id_field(p, "place_id", v_place_id)
    source_id = data_id or place_id
    if not name or not source_id:
        return None
    coords = pluck(p, "coords", v_coords)
    return SourceRecord(
        source="google_maps",
        source_id=source_id,
        name=name,
        categories=pluck(p, "categories", v_categories) or [],
        address=_address(p, name),
        lat=coords[0] if coords else None,
        lng=coords[1] if coords else None,
        phone_raw=_phone(p),
        website=pluck(p, "website", v_website),
        email=None,
        rating=pluck(p, "rating", v_rating),
        review_count=pluck(p, "review_count", v_count),
        extra={
            "place_id": place_id,
            "data_id": data_id,
            "cid": _cid(data_id),
            "kg_mid": pluck(p, "kg_mid", v_str),
            "hours": pluck(p, "hours", lambda v: v if isinstance(v, list) else None),
            "plus_code": pluck(p, "plus_code", v_plus_code),
            "phone_display": pluck(p, "phone_display", v_phone),
            "timezone": pluck(p, "timezone", v_str),
            "type": pluck(p, "type", v_str),
            "parser_version": PARSER_VERSION,
        },
        raw=p,
    )


def parse_entries(entries: list) -> list[SourceRecord]:
    records: list[SourceRecord] = []
    for entry in entries:
        place = get_path(entry, P.PLACE_IN_ENTRY)
        if place is None:  # ad-only entry: payload lives in e[5], skipped by design
            continue
        try:
            rec = parse_place(place)
        except Exception:  # defensive: one odd entry must never sink the page
            log.exception("maps parser failed on one entry")
            rec = None
        if rec is not None:
            records.append(rec)
    return records


def parse_search_response(body: str) -> list[SourceRecord]:
    """Strip `)]}'`, walk `d[64][i][1]`, return one SourceRecord per organic listing."""
    entries = result_entries(decode_body(body))
    return parse_entries(entries) if entries else []
