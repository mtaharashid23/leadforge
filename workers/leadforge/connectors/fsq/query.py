"""Query a local Foursquare OS Places country extract (parquet) for one search area."""

from __future__ import annotations

import math
import os
from pathlib import Path

from leadforge.common.models import SourceRecord
from leadforge.common.terms import FILLER, is_ascii_term, word_pattern

ATTRIBUTION = "Foursquare OS Places (Apache-2.0)"
DATA_DIR = Path(os.environ.get("FSQ_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "fsq"))
COLUMNS = ("fsq_place_id", "name", "latitude", "longitude", "address", "locality", "region", "postcode", "country",
           "tel", "website", "email", "fsq_category_labels", "date_closed", "date_created")


def extract_path(country: str) -> Path:
    return DATA_DIR / f"{country.upper()}.parquet"


_columns_cache: dict[tuple[str, float], set[str]] = {}


def columns_of(path: Path) -> set[str]:
    """Columns of a local extract (cached per file version). Extracts made before a column was added lack it."""
    import duckdb

    key = (str(path), path.stat().st_mtime)
    if key not in _columns_cache:
        con = duckdb.connect(database=":memory:")
        try:
            _columns_cache[key] = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()}
        finally:
            con.close()
    return _columns_cache[key]


def available(country: str | None) -> bool:
    return bool(country) and extract_path(country).is_file()


def _labels(value) -> list[str]:
    """Category labels look like "Dining and Drinking > Restaurant > Pizzeria"; keep the most specific part."""
    out: list[str] = []
    for label in value or []:
        leaf = str(label).split(">")[-1].strip()
        if leaf and leaf not in out:
            out.append(leaf)
    return out




def match_words(keywords: list[str]) -> list[str]:
    """Each keyword phrase plus its distinctive words: "beauty salon" -> ["beauty salon", "beauty", "salon"].
    Foursquare labels are short ("Hair Salon"), so whole-phrase matching alone misses most places."""
    out: list[str] = []
    for k in keywords:
        k = (k or "").strip().lower()
        if not k:
            continue
        for w in [k, *k.split()]:
            if (w == k or (len(w) >= 4 and w not in FILLER)) and w not in out:
                out.append(w)
    return out


def category_words(keywords: list[str]) -> list[str]:
    """Trade synonyms from the multilingual preset table, for matching Foursquare categories only: "florist"
    -> "flowers", "flower shop"... so "Retail > Flower Store" is found (live: Leeds florists, 1 of 25)."""
    from leadforge.connectors.osm import tags

    out: list[str] = []
    for k in keywords:
        key = tags.preset_for(k or "")
        # whole phrases only: split words would let "salle de sport" match every "Sports and Recreation" place
        for w in [key, *tags.SYNONYMS.get(key, [])] if key else []:
            w = " ".join(w.lower().split())
            if len(w) >= 3 and w not in FILLER and w not in out:
                out.append(w)
    return out


def search(country: str, lat: float, lng: float, radius_m: float, keywords: list[str], path: Path | None = None) -> list[SourceRecord]:
    """Open places inside the circle whose name or category matches any keyword, or whose category matches a
    known synonym of one (synonyms never match names: "Flowers Bar" is not a florist)."""
    import duckdb  # imported lazily so the rest of the worker does not need it loaded

    path = path or extract_path(country)
    d_lat = radius_m / 111_320
    d_lng = radius_m / (111_320 * max(0.01, math.cos(math.radians(lat))))
    words = match_words(keywords)
    if not words:
        return []
    cat_only = [w for w in category_words(keywords) if w not in words]
    # Whole words (so "pest" never matches "Pesto"); scripts without ASCII word boundaries use a plain
    # substring match, which is right for them (no "word inside a longer word" problem at this length).
    clauses: list[str] = []
    params: list = [str(path), lat - d_lat, lat + d_lat, lng - d_lng, lng + d_lng]
    for w in words:
        if is_ascii_term(w):
            clauses += ["regexp_matches(lower(name), ?)", "regexp_matches(lower(array_to_string(fsq_category_labels, ' ')), ?)"]
            params += [word_pattern(w)] * 2
        else:
            clauses += ["lower(name) LIKE ?", "lower(array_to_string(fsq_category_labels, ' ')) LIKE ?"]
            params += [f"%{w}%"] * 2
    for w in cat_only:
        if is_ascii_term(w):
            clauses.append("regexp_matches(lower(array_to_string(fsq_category_labels, ' ')), ?)")
            params.append(word_pattern(w))
        else:
            clauses.append("lower(array_to_string(fsq_category_labels, ' ')) LIKE ?")
            params.append(f"%{w}%")
    match = " OR ".join(clauses)
    have = columns_of(path)
    con = duckdb.connect(database=":memory:")
    try:
        rows = con.execute(
            f"""SELECT {', '.join(c if c in have else f'NULL AS {c}' for c in COLUMNS)} FROM read_parquet(?)
                 WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?
                   AND date_closed IS NULL AND name IS NOT NULL AND ({match})""",
            params,
        ).fetchall()
    finally:
        con.close()

    records: list[SourceRecord] = []
    for r in rows:
        row = dict(zip(COLUMNS, r))
        if _haversine_m(lat, lng, row["latitude"], row["longitude"]) > radius_m:
            continue
        if sum(ch.isalpha() for ch in row["name"]) < 3:
            continue  # user-made junk places ("F", "M h") are not businesses we can name in a lead list
        address = ", ".join(p for p in (row["address"], row["locality"], row["region"], row["postcode"]) if p) or None
        records.append(SourceRecord(
            source="fsq", source_id=row["fsq_place_id"], name=row["name"].strip(), categories=_labels(row["fsq_category_labels"]),
            address=address, lat=row["latitude"], lng=row["longitude"], phone_raw=row["tel"], website=row["website"],
            email=row["email"], raw=None,
            extra={"attribution": ATTRIBUTION, "date_created": str(row["date_created"]) if row["date_created"] else None},
        ))
    return records


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))
