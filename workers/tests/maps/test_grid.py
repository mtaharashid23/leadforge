from __future__ import annotations

import math

import pytest

from leadforge.connectors.maps.grid import MIN_SIZE_M, Cell, initial_cells, inside, split, zoom_for

M_PER_DEG_LAT = 111_320.0


def _cell_box(c: Cell, ref_lat: float):
    """Cell square in degrees; the tiling is a local flat projection around `ref_lat`."""
    dlat = (c.size_m / 2) / M_PER_DEG_LAT
    dlng = (c.size_m / 2) / (M_PER_DEG_LAT * math.cos(math.radians(ref_lat)))
    return c.lat - dlat, c.lat + dlat, c.lng - dlng, c.lng + dlng


def test_inside_haversine():
    # Karachi centre -> a point ~1.11 km due north.
    assert inside(24.87, 67.01, 24.86, 67.01, 1.2)
    assert not inside(24.87, 67.01, 24.86, 67.01, 1.0)
    assert inside(24.86, 67.01, 24.86, 67.01, 0.01)
    # Longitude degrees shrink with latitude: 0.01 deg lng at 60N ~ 0.556 km.
    assert inside(60.0, 10.01, 60.0, 10.0, 0.6)
    assert not inside(60.0, 10.01, 60.0, 10.0, 0.5)


def test_initial_cells_cover_circle():
    lat, lng, r = 24.86, 67.01, 5.0
    cells = initial_cells(lat, lng, r)
    assert 10 <= len(cells) <= 25
    for c in cells:
        assert 1500 <= c.size_m <= 2500
        assert c.depth == 0
        assert c.zoom == zoom_for(c.size_m, c.lat)
    # Every sampled point inside the circle falls inside some cell.
    boxes = [_cell_box(c, lat) for c in cells]
    for i in range(-20, 21):
        for j in range(-20, 21):
            plat = lat + (i / 20) * (r * 1000 / M_PER_DEG_LAT)
            plng = lng + (j / 20) * (r * 1000 / (M_PER_DEG_LAT * math.cos(math.radians(lat))))
            if not inside(plat, plng, lat, lng, r):
                continue
            assert any(b[0] - 1e-9 <= plat <= b[1] + 1e-9 and b[2] - 1e-9 <= plng <= b[3] + 1e-9 for b in boxes), (plat, plng)
    # Corner cells of the bbox tiling that lie fully outside the circle are dropped:
    # r = 8 km -> 8x8 tiling of 2 km cells; each corner cell's nearest point is ~8.49 km out.
    big = initial_cells(lat, lng, 8.0)
    assert len(big) == 64 - 4
    assert all(c.size_m == pytest.approx(2000.0) for c in big)
    # Tiny radius -> a single cell centred on the point.
    one = initial_cells(lat, lng, 0.5)
    assert len(one) == 1
    assert one[0].lat == pytest.approx(lat) and one[0].lng == pytest.approx(lng)


def test_split_halves_and_increments_zoom():
    parent = Cell(lat=24.86, lng=67.01, zoom=15, size_m=2000.0, depth=0)
    kids = split(parent)
    assert len(kids) == 4
    for k in kids:
        assert k.size_m == pytest.approx(1000.0)
        assert k.zoom == 16
        assert k.depth == 1
        # Child centres sit a quarter of the parent size away on each axis.
        assert abs(k.lat - parent.lat) * M_PER_DEG_LAT == pytest.approx(500, rel=1e-3)
    assert {(k.lat > parent.lat, k.lng > parent.lng) for k in kids} == {
        (True, True), (True, False), (False, True), (False, False)}


def test_split_stops_at_min_size():
    assert MIN_SIZE_M == 250
    c = Cell(lat=24.86, lng=67.01, zoom=15, size_m=2000.0, depth=0)
    sizes = []
    while True:
        kids = split(c)
        if not kids:
            break
        c = kids[0]
        sizes.append(c.size_m)
    assert sizes == [1000.0, 500.0, 250.0]
    assert split(c) == []  # a cell at min size never splits again
    assert split(Cell(24.86, 67.01, 18, 499.0, 2)) == []
    assert len(split(Cell(24.86, 67.01, 17, 500.0, 2))) == 4


def test_zoom_for_is_monotonic_and_sane():
    assert zoom_for(2000, 24.86) > zoom_for(8000, 24.86)
    assert 13 <= zoom_for(2000, 24.86) <= 17
    assert zoom_for(250, 0) <= 21
    assert zoom_for(10_000_000, 0) >= 3
