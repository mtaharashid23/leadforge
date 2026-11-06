"""How much of an area did we probably find? (spec §4.3, §23.2)

Two sources that search independently overlap more when both see most of what exists. Chapman's
capture–recapture estimator turns (n1, n2, overlap m) into an estimate of the total:

    N = (n1 + 1)(n2 + 1) / (m + 1) − 1

It assumes independent sources, which Maps/OSM/FSQ only roughly are, so the result is shown as a
band (high ≥ 0.8, medium ≥ 0.5, low), never as an exact percentage. With fewer than 3 shared
businesses, or only one source, the band is "insufficient": we cannot tell.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations

MIN_OVERLAP = 3
HIGH, MEDIUM = 0.8, 0.5


@dataclass
class CellEstimate:
    found: int
    by_source: dict[str, int]
    overlaps: dict[str, int]
    estimate: int | None
    coverage: float | None
    band: str
    basis: str | None = None
    notes: list[str] = field(default_factory=list)


def chapman(n1: int, n2: int, m: int) -> float:
    return (n1 + 1) * (n2 + 1) / (m + 1) - 1


def estimate_cell(businesses: list[set[str]]) -> CellEstimate:
    """`businesses`: for each business in the cell, the set of sources that found it."""
    found = len(businesses)
    sources = sorted({s for b in businesses for s in b})
    by_source = {s: sum(1 for b in businesses if s in b) for s in sources}
    overlaps = {f"{a}|{b}": sum(1 for x in businesses if a in x and b in x) for a, b in combinations(sources, 2)}
    if found == 0:
        return CellEstimate(0, {}, {}, None, None, "empty")
    if len(sources) < 2:
        return CellEstimate(found, by_source, overlaps, None, None, "insufficient", basis=f"only {sources[0]}")
    pair, m = max(overlaps.items(), key=lambda kv: (kv[1], -abs(by_source[kv[0].split('|')[0]] - by_source[kv[0].split('|')[1]])))
    if m < MIN_OVERLAP:
        return CellEstimate(found, by_source, overlaps, None, None, "insufficient", basis=f"{pair} overlap {m} < {MIN_OVERLAP}")
    a, b = pair.split("|")
    est = max(found, math.ceil(chapman(by_source[a], by_source[b], m)))
    cov = round(found / est, 3) if est else None
    band = "high" if cov >= HIGH else "medium" if cov >= MEDIUM else "low"
    return CellEstimate(found, by_source, overlaps, est, cov, band, basis=pair)


def summarise(cells: list[CellEstimate]) -> dict:
    bands = {k: 0 for k in ("high", "medium", "low", "insufficient", "empty")}
    for c in cells:
        bands[c.band] += 1
    measured = [c for c in cells if c.estimate is not None]
    found_measured = sum(c.found for c in measured)
    est_measured = sum(c.estimate for c in measured)
    overall = round(found_measured / est_measured, 3) if est_measured else None
    band = None if overall is None else "high" if overall >= HIGH else "medium" if overall >= MEDIUM else "low"
    return {"cells": len(cells), "bands": bands, "found": sum(c.found for c in cells),
            "measured_found": found_measured, "measured_estimate": est_measured or None, "coverage": overall, "band": band}
