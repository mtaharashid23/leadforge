"""Lead score v0 (Phase 1 ruling): reachability 40, website 15, evidence 25, niche fit 20."""

from __future__ import annotations

import re
from typing import Any

MODEL_VERSION = "v0"


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def score(biz: dict[str, Any], contacts: list[dict[str, Any]], keywords: list[str]) -> tuple[int, dict[str, int]]:
    kinds = {c["kind"] for c in contacts}

    reach = 0
    if "email" in kinds or biz.get("email"):
        reach += 25
    if biz.get("phone_e164") or "phone" in kinds:
        reach += 10
    if "whatsapp" in kinds:
        reach += 5

    website = 15 if biz.get("website") else 0

    evidence = 0
    reviews = biz.get("review_count") or 0
    evidence += 15 if reviews >= 50 else 10 if reviews >= 10 else 5 if reviews >= 1 else 0
    rating = biz.get("rating")
    if rating is not None:
        evidence += 10 if float(rating) >= 4.0 else 5 if float(rating) >= 3.0 else 0

    haystack = " ".join([biz.get("name") or "", *(biz.get("categories") or [])]).lower()
    hay_words = _words(haystack)
    fit = 0
    for kw in keywords:
        kw = kw.lower().strip()
        if kw and kw in haystack:
            fit = 20
            break
        if _words(kw) & hay_words:
            fit = max(fit, 10)

    parts = {"reach": reach, "website": website, "evidence": evidence, "fit": fit}
    return min(100, sum(parts.values())), parts
