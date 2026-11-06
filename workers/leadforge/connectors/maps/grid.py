"""Adaptive quadtree over a search circle (spec §5.3).

A logged-out Maps search returns at most 20 places, so a cell that comes back full is split into
4 children (zoom + 1, half size) until children would drop below MIN_SIZE_M.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

EARTH_RADIUS_KM = 6371.0088
M_PER_DEG_LAT = 111_320.0
MIN_SIZE_M = 250
INITIAL_CELL_M = 2000.0
# Web Mercator ground resolution at zoom 0 (m/px at the equator) and the viewport side we fit
# the cell into (the 720 px height of the engine's 1280x720 viewport).
_M_PER_PX_Z0 = 156_543.03392
_VIEWPORT_PX = 720
_MIN_ZOOM, _MAX_ZOOM = 3, 21


@dataclass(frozen=True)
class Cell:
    lat: float
    lng: float
    zoom: int
    size_m: float
    depth: int


def _m_per_deg_lng(lat: float) -> float:
    return M_PER_DEG_LAT * max(math.cos(math.radians(lat)), 1e-6)


def zoom_for(size_m: float, lat: float) -> int:
    """Deepest zoom whose viewport still spans a cell of `size_m` metres at this latitude."""
    span_z0 = _M_PER_PX_Z0 * math.cos(math.radians(lat)) * _VIEWPORT_PX
    z = math.floor(math.log2(span_z0 / max(size_m, 1.0)))
    return max(_MIN_ZOOM, min(_MAX_ZOOM, z))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def inside(lat: float, lng: float, centre_lat: float, centre_lng: float, radius_km: float) -> bool:
    return haversine_km(lat, lng, centre_lat, centre_lng) <= radius_km


def initial_cells(lat: float, lng: float, radius_km: float, cell_m: float = INITIAL_CELL_M) -> list[Cell]:
    """Square tiling of the circle's bounding box at ~cell_m cells, minus cells fully outside it."""
    diameter_m = 2 * radius_km * 1000
    n = max(1, math.ceil(diameter_m / cell_m))
    size_m = diameter_m / n
    radius_m = radius_km * 1000
    m_lng = _m_per_deg_lng(lat)
    cells: list[Cell] = []
    for row in range(n):
        for col in range(n):
            # Cell centre offset from the circle centre, in metres (local flat approximation).
            dy = -radius_m + (row + 0.5) * size_m
            dx = -radius_m + (col + 0.5) * size_m
            # Nearest point of the cell square to the circle centre.
            ny = max(abs(dy) - size_m / 2, 0.0)
            nx = max(abs(dx) - size_m / 2, 0.0)
            if math.hypot(nx, ny) > radius_m:
                continue
            clat = lat + dy / M_PER_DEG_LAT
            clng = lng + dx / m_lng
            cells.append(Cell(lat=clat, lng=clng, zoom=zoom_for(size_m, clat), size_m=size_m, depth=0))
    return cells


def contains(cell: Cell, lat: float, lng: float) -> bool:
    """True if the point lies inside the cell's square."""
    half = cell.size_m / 2
    return (abs(lat - cell.lat) * M_PER_DEG_LAT <= half
            and abs(lng - cell.lng) * _m_per_deg_lng(cell.lat) <= half)


def split(cell: Cell) -> list[Cell]:
    """Four children (zoom + 1, half size); [] once a child would be smaller than MIN_SIZE_M."""
    half = cell.size_m / 2
    if half < MIN_SIZE_M:
        return []
    off = cell.size_m / 4
    dlat = off / M_PER_DEG_LAT
    dlng = off / _m_per_deg_lng(cell.lat)
    zoom = min(cell.zoom + 1, _MAX_ZOOM)
    return [
        Cell(lat=cell.lat + sy * dlat, lng=cell.lng + sx * dlng, zoom=zoom, size_m=half, depth=cell.depth + 1)
        for sy in (1, -1)
        for sx in (-1, 1)
    ]
