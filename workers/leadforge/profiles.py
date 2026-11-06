"""How a search's niche profile (params.profile, a snapshot) shapes discovery and scoring (spec §6).

Google Maps is the costly source (one page load per cell and query), so it gets the user's keywords
plus at most MAPS_EXTRA_SYNONYMS profile synonyms. OSM and Foursquare are cheap and get every term.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

MAPS_EXTRA_SYNONYMS = 2


def _norm(text: str | None) -> str:
    from anyascii import anyascii

    s = anyascii(unicodedata.normalize("NFKC", text or "")).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def profile(params: dict[str, Any]) -> dict[str, Any]:
    return params.get("profile") or {}


def maps_queries(params: dict[str, Any]) -> list[str]:
    out = list(params["keywords"])
    for s in profile(params).get("synonyms", []):
        if len(out) >= len(params["keywords"]) + MAPS_EXTRA_SYNONYMS:
            break
        if s not in out:
            out.append(s)
    return out


def all_terms(params: dict[str, Any]) -> list[str]:
    out = list(params["keywords"])
    for s in profile(params).get("synonyms", []):
        if s not in out:
            out.append(s)
    return out


def excluded(name: str | None, categories: list[str] | None, params: dict[str, Any]) -> str | None:
    """The exclusion phrase that rules this business out, or None."""
    hay = f" {_norm(name)} {_norm(' '.join(categories or []))} "
    for phrase in profile(params).get("exclusions", []):
        p = _norm(phrase)
        if p and f" {p} " in hay:
            return phrase
    return None


def need_signals(params: dict[str, Any]) -> list[str] | None:
    """The profile's need signals; None when the search has no profile (default need behaviour)."""
    prof = profile(params)
    return list(prof.get("need_signals", [])) if prof else None
