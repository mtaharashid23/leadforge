"""Public review data a business publishes on its own website (schema.org AggregateRating / Review in
JSON-LD), for the "reviews" signal (Phase 4 Task 4). Google hides review lists from logged-out visitors
and we do not dig them out, so this is the review source we read. Self-published numbers are shown as
such and only fill the Size dimension when no other source has a count."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _num(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _date(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).strip()[:25].replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _types(node: dict) -> list:
    t = node.get("@type")
    return t if isinstance(t, list) else [t]


def from_jsonld(items: list[dict], page_url: str | None) -> dict | None:
    best: tuple[float, int] | None = None  # (rating on a 5 scale, count)
    newest: datetime | None = None
    for node in _walk(items):
        if "Review" in _types(node) and (d := _date(node.get("datePublished"))):
            newest = max(newest, d) if newest else d
        if "ratingValue" not in node or not (node.get("reviewCount") or node.get("ratingCount")):
            continue
        value, scale = _num(node.get("ratingValue")), _num(node.get("bestRating")) or 5.0
        count = _num(node.get("reviewCount") or node.get("ratingCount"))
        if value is None or count is None or not (0 < value <= scale) or count < 1 or scale <= 0:
            continue
        rating, n = round(value / scale * 5, 1), int(count)
        if best is None or n > best[1]:
            best = (rating, n)
    if best is None:
        return None
    rating, count = best
    summary = f"{rating:g}★ from {count} review{'s' if count != 1 else ''} on its website"
    if newest:
        summary += f" (newest {newest.strftime('%B %Y')})"
    return {"rating": rating, "count": count, "newest": newest, "summary": summary, "evidence_url": page_url}
