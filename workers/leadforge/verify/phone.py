"""Verified phone without paid HLR (spec §8): valid number AND (≥ 2 independent sources OR a
WhatsApp link the business published itself)."""

from __future__ import annotations

import phonenumbers

INDEPENDENT = frozenset({"google_maps", "osm", "fsq", "website"})


def verdict(e164: str | None, sources: set[str], *, whatsapp_published: bool) -> str | None:
    if not e164:
        return None
    try:
        num = phonenumbers.parse(e164, None)
    except phonenumbers.NumberParseException:
        return "invalid"
    if not phonenumbers.is_valid_number(num):
        return "invalid"
    if len(sources & INDEPENDENT) >= 2 or whatsapp_published:
        return "verified"
    return "plausible"
