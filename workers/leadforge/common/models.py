"""Normalised shapes shared by every connector (spec §4.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SourceRecord:
    """One business as a single source saw it, before dedupe/merge.

    source:    "google_maps" | "osm"
    source_id: stable id within that source (Maps data id "0x..:0x..", OSM "node/123")
    """

    source: str
    source_id: str
    name: str
    categories: list[str] = field(default_factory=list)
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    phone_raw: str | None = None
    website: str | None = None
    email: str | None = None
    rating: float | None = None
    review_count: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    raw: Any | None = None
