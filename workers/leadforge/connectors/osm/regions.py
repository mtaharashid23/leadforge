"""Which areas our own Overpass covers (Geofabrik regions loaded with `php artisan leadforge:osm-regions`).

Searches outside every loaded region skip our server: it would answer "0 elements", which looks exactly
like "no businesses here". Region borders come from Geofabrik's .poly files (polygon, with holes).
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

OSM_DIR = Path(os.environ.get("OSM_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "osm"))
MANIFEST = "regions.json"

Ring = list[tuple[float, float]]  # (lng, lat)


def parse_poly(text: str) -> list[tuple[Ring, bool]]:
    """Osmosis .poly → [(ring, is_hole)]. Format: name, then sections (id line, "lon lat" lines, END), END."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    rings: list[tuple[Ring, bool]] = []
    i = 1  # first line is the file name
    while i < len(lines) and lines[i] != "END":
        hole = lines[i].startswith("!")
        i += 1
        ring: Ring = []
        while i < len(lines) and lines[i] != "END":
            lon, lat = lines[i].split()[:2]
            ring.append((float(lon), float(lat)))
            i += 1
        rings.append((ring, hole))
        i += 1  # skip the section END
    return rings


def _in_ring(lng: float, lat: float, ring: Ring) -> bool:
    inside = False
    j = len(ring) - 1
    for k in range(len(ring)):
        xi, yi = ring[k]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = k
    return inside


def in_poly(lng: float, lat: float, rings: list[tuple[Ring, bool]]) -> bool:
    outer = any(_in_ring(lng, lat, r) for r, hole in rings if not hole)
    return outer and not any(_in_ring(lng, lat, r) for r, hole in rings if hole)


@lru_cache(maxsize=1)
def _loaded(mtime: float) -> list[tuple[str, list[tuple[Ring, bool]]]]:
    data = json.loads((OSM_DIR / MANIFEST).read_text(encoding="utf-8"))
    out = []
    for region in data.get("regions", []):
        poly = OSM_DIR / region["poly"]
        if poly.is_file():
            out.append((region["id"], parse_poly(poly.read_text(encoding="utf-8"))))
    return out


def manifest_exists() -> bool:
    return (OSM_DIR / MANIFEST).is_file()


def covering_region(lat: float, lng: float) -> str | None:
    """Id of the loaded region containing the point, or None."""
    path = OSM_DIR / MANIFEST
    if not path.is_file():
        return None
    for rid, rings in _loaded(path.stat().st_mtime):
        if in_poly(lng, lat, rings):
            return rid
    return None


def own_server_covers(lat: float | None, lng: float | None) -> bool:
    """True when our Overpass should be asked: the point is inside a loaded region. Without a manifest
    (an older single-region setup) we cannot tell, so the server is asked and mirrors stay as fallback."""
    if lat is None or lng is None or not manifest_exists():
        return True
    return covering_region(lat, lng) is not None
