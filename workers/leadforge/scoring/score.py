"""Lead score v1 (spec §10 + §23.1): five dimensions rated 0–5, weighted, renormalised over the
dimensions we could actually measure. `confidence` = share of weight measured; below 0.6 the tier is
provisional. Timing/intent signals arrive in Phase 3/4, so timing is "unknown" for now."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MODEL_VERSION = "v1"
WEIGHTS = {"fit": 25, "need": 25, "timing": 20, "reach": 15, "size": 15}
TIERS = [(80, "strong"), (65, "promising"), (50, "plausible")]
PROVISIONAL_BELOW = 0.6

_EMAIL_REACH = {"valid": 5, "valid_soft": 4, "likely_valid": 4, "risky": 2, "unknown": 2, None: 2}
_PHONE_REACH = {"verified": 3, "plausible": 2}


@dataclass
class ScoreResult:
    total: int
    parts: dict[str, int | None]
    measured: list[str]
    confidence: float
    tier: str
    provisional: bool
    reasons: dict[str, str] = field(default_factory=dict)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _fit(biz: dict, keywords: list[str]) -> tuple[int | None, str]:
    if not keywords:
        return None, "no keywords"
    hay = " ".join([biz.get("name") or "", *(biz.get("categories") or [])]).lower()
    best = 0
    for kw in keywords:
        kw = kw.lower().strip()
        if kw and kw in hay:
            return 5, f"matches “{kw}”"
        if _words(kw) & _words(hay):
            best = 3
    return best, "partial keyword match" if best else "no keyword in name or category"


def _need(biz: dict) -> tuple[int | None, str]:
    if not biz.get("website") and biz.get("enrich_note") == "no website":
        return 5, "no website"
    note = biz.get("enrich_note")
    if biz.get("website") and note in ("unreachable",):
        return 4, "website unreachable"
    issues = (biz.get("site_audit") or {}).get("issues")
    if issues is None:
        return None, "website not audited yet"
    if not issues:
        return 1, "website looks healthy"
    return min(5, 1 + len(issues)), ", ".join(issues[:4])


def _reach(biz: dict, contacts: list[dict]) -> tuple[int, str]:
    email_verdicts = [c.get("verdict") for c in contacts if c["kind"] == "email" and c.get("verdict") != "invalid"]
    email = max((_EMAIL_REACH.get(v, 2) for v in email_verdicts), default=0)
    phone = _PHONE_REACH.get(biz.get("phone_verdict"), 0)
    if any(c["kind"] == "whatsapp" for c in contacts):
        phone = max(phone, 3)
    social = 1 if any(c["kind"] == "social" for c in contacts) else 0
    value = max(email, phone, social)
    reason = ("email " + str(max(email_verdicts, key=lambda v: _EMAIL_REACH.get(v, 2)) or "unverified")) if email == value and email \
        else "phone/WhatsApp" if phone == value and phone else "social only" if social else "no contact route"
    return value, reason


def _size(biz: dict) -> tuple[int | None, str]:
    reviews = biz.get("review_count")
    if reviews is not None:
        return (5 if reviews >= 100 else 4 if reviews >= 50 else 3 if reviews >= 10 else 2 if reviews >= 1 else 1), f"{reviews} reviews"
    if biz.get("rating") is not None:
        return 2, "rated, review count unknown"
    return None, "no size signal"


def score(biz: dict[str, Any], contacts: list[dict[str, Any]], keywords: list[str]) -> ScoreResult:
    dims: dict[str, tuple[int | None, str]] = {
        "fit": _fit(biz, keywords), "need": _need(biz), "timing": (None, "intent signals arrive in Phase 3"),
        "reach": _reach(biz, contacts), "size": _size(biz),
    }
    parts = {k: v[0] for k, v in dims.items()}
    measured = [k for k, v in parts.items() if v is not None]
    w_measured = sum(WEIGHTS[k] for k in measured)
    total = round(sum(parts[k] / 5 * WEIGHTS[k] for k in measured) / w_measured * 100) if w_measured else 0
    confidence = round(w_measured / 100, 2)
    tier = next((name for floor, name in TIERS if total >= floor), "low")
    return ScoreResult(total, parts, measured, confidence, tier, confidence < PROVISIONAL_BELOW,
                       {k: v[1] for k, v in dims.items()})
