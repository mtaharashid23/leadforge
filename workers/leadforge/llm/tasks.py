"""AI tasks with rule fallbacks (spec §6 step 2, §10). Every function works with LLM_MODE=off."""

from __future__ import annotations

from typing import Any

from leadforge.connectors.osm import tags
from leadforge.llm import gateway

LANG_BY_COUNTRY = {"PK": "Urdu", "AE": "Arabic", "SA": "Arabic", "QA": "Arabic", "KW": "Arabic", "OM": "Arabic", "BH": "Arabic",
                   "EG": "Arabic", "DE": "German", "AT": "German", "CH": "German", "FR": "French", "BE": "French", "ES": "Spanish",
                   "MX": "Spanish", "TR": "Turkish", "IN": "Hindi"}


def rule_suggestions(keywords: list[str], existing: list[str]) -> list[str]:
    """Synonyms from the multilingual preset table for every keyword we recognise."""
    have = {tags.normalise(x) for x in existing}
    out: list[str] = []
    for kw in keywords:
        key = tags.preset_for(kw)
        if key is None:
            for word in tags.normalise(kw).split():
                key = key or tags.preset_for(word)
        if key is None:
            continue
        for term in [key, *tags.SYNONYMS.get(key, [])]:
            n = tags.normalise(term)
            if n and n not in have and term not in out:
                out.append(term)
                have.add(n)
    return out[:30]


def ai_suggestions(conn, workspace_id: int | None, profile: dict[str, Any], country: str | None) -> list[str] | None:
    lang = LANG_BY_COUNTRY.get((country or "").upper())
    system = ("You help build Google Maps search terms for B2B lead generation. Reply with JSON only: "
              '{"keywords": ["...", ...]} - 10 to 15 short search terms (1-4 words) a business of this kind would be '
              "listed under, including close sub-niches" + (f", plus 3-5 terms in {lang}" if lang else "") + ". No explanations.")
    user = (f"Offer: {profile.get('offer') or '-'}\nIdeal customer: {profile.get('ideal_customer') or '-'}\n"
            f"Current keywords: {', '.join(profile.get('keywords', []))}\nAlready have: {', '.join(profile.get('synonyms', []))}")
    data = gateway.complete_json("expand_keywords", system, user, ["keywords"], conn=conn, workspace_id=workspace_id,
                                 validate=lambda d: isinstance(d["keywords"], list))
    if not data:
        return None
    have = {tags.normalise(x) for x in [*profile.get("keywords", []), *profile.get("synonyms", [])]}
    out = []
    for k in data["keywords"]:
        if isinstance(k, str) and 2 <= len(k.strip()) <= 60 and tags.normalise(k) not in have:
            out.append(k.strip().lower())
            have.add(tags.normalise(k))
    return out[:15]


def icebreaker(conn, workspace_id: int | None, biz: dict[str, Any], profile: dict[str, Any]) -> str | None:
    """A 2-sentence opener grounded only in facts we found (no invented claims)."""
    audit = biz.get("site_audit") or {}
    facts = [f"Business: {biz.get('name')}", f"Category: {biz.get('primary_category') or '-'}",
             f"Google rating: {biz.get('rating') or '-'}",
             f"Website: {'none found' if not biz.get('website') else 'yes'}",
             f"Website issues: {', '.join(audit.get('issues') or []) or 'none found'}"]
    system = ("Write a short, friendly cold-email opener (max 2 sentences, under 45 words) to a business, using ONLY the facts "
              "given. No flattery you cannot back up, no made-up details, no emojis, no subject line. Reply with JSON only: "
              '{"text": "..."}')
    user = f"Our offer: {profile.get('offer') or 'our services'}\n" + "\n".join(facts)
    data = gateway.complete_json("icebreaker", system, user, ["text"], conn=conn, workspace_id=workspace_id, max_tokens=120,
                                 validate=lambda d: isinstance(d["text"], str) and 10 <= len(d["text"]) <= 400)
    return data["text"].strip() if data else None


def classify_fit(conn, workspace_id: int | None, biz: dict[str, Any], profile: dict[str, Any]) -> dict | None:
    """{"fit": 0-5, "reason": "..."} for a lead the rules were unsure about, or None."""
    audit = biz.get("site_audit") or {}
    system = ("You judge whether a business is a likely customer for an offer. Reply with JSON only: "
              '{"fit": <integer 0-5>, "reason": "<max 12 words>"}. 5 = clearly a buyer, 0 = clearly not '
              "(wrong industry, a supplier or competitor of the offer, a government office, etc.).")
    user = (f"Offer: {profile.get('offer') or '-'}\nIdeal customer: {profile.get('ideal_customer') or '-'}\n"
            f"Business: {biz.get('name')}\nCategories: {', '.join(biz.get('categories') or []) or '-'}\n"
            f"Website title: {audit.get('title') or '-'}\nWebsite: {'yes' if biz.get('website') else 'none'}")
    return gateway.complete_json("classify_fit", system, user, ["fit", "reason"], conn=conn, workspace_id=workspace_id, max_tokens=80,
                                 validate=lambda d: isinstance(d["fit"], int) and 0 <= d["fit"] <= 5 and isinstance(d["reason"], str))
