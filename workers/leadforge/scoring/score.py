"""Lead score v1 (spec §10 + §23.1): five dimensions rated 0–5, weighted, renormalised over the
dimensions we could actually measure. `confidence` = share of weight measured; below 0.6 the tier is
provisional. Timing comes from dated buying signals (Phase 4): only signals from the last 120 days score,
so an old or undated one never ranks a lead below one with no signal at all."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from leadforge.common.terms import FILLER
from leadforge.signals import TIMING_KINDS

MODEL_VERSION = "v3"  # v3: Timing from dated buying signals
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


def _fit(biz: dict, keywords: list[str], exclusion: str | None = None) -> tuple[int | None, str]:
    if exclusion:
        return 0, f"excluded by “{exclusion}”"
    if not keywords:
        return None, "no keywords"
    hay = " ".join([biz.get("name") or "", *(biz.get("categories") or [])]).lower()
    best = 0
    for kw in keywords:
        kw = kw.lower().strip()
        if kw and kw in hay:
            return 5, f"matches “{kw}”"
        if (_words(kw) - FILLER) & _words(hay):
            best = 3
    return best, "partial keyword match" if best else "no keyword in name or category"


SIGNAL_LABEL = {"no_website": "no website", "site_issues": "website issues", "no_analytics": "no analytics",
                "no_booking": "no online booking", "low_rating": "low rating", "no_social": "no social profiles"}


def _signal(name: str, biz: dict, contacts: list[dict]) -> int | None:
    """Strength 1-5 of one need signal, or None when we cannot tell yet."""
    no_site = not biz.get("website") and biz.get("enrich_note") == "no website"
    audit = biz.get("site_audit") or {}
    issues = audit.get("issues")
    tech = biz.get("tech") or []
    if name == "no_website":
        return 5 if no_site else (1 if biz.get("website") else None)
    if name == "site_issues":
        if no_site:
            return None
        if biz.get("website") and biz.get("enrich_note") == "unreachable":
            return 4
        return None if issues is None else (1 if not issues else min(5, 1 + len(issues)))
    if name == "no_analytics":
        return None if issues is None else (4 if "no_analytics" in issues else 1)
    if name == "no_booking":
        if no_site:
            return 4
        return None if issues is None else (1 if any(t.get("category") == "booking" for t in tech) else 4)
    if name == "low_rating":
        r = biz.get("rating")
        return None if r is None else (5 if float(r) < 3.5 else 4 if float(r) < 4.0 else 1)
    if name == "no_social":
        return 1 if any(c["kind"] == "social" for c in contacts) else 3
    return None


def _need_from_signals(biz: dict, contacts: list[dict], signals: list[str]) -> tuple[int | None, str]:
    if not signals:
        return None, "this offer has no need signals"
    measured = [(s, v) for s in signals if (v := _signal(s, biz, contacts)) is not None]
    if not measured:
        return None, "not measured yet"
    best = max(v for _, v in measured)
    strong = [SIGNAL_LABEL.get(s, s) for s, v in measured if v >= 4]
    return best, ", ".join(strong) if strong else "no clear need"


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


def _size_from(reviews: int) -> int:
    return 5 if reviews >= 100 else 4 if reviews >= 50 else 3 if reviews >= 10 else 2 if reviews >= 1 else 1


def _size(biz: dict, signals: list[dict] | None = None) -> tuple[int | None, str]:
    reviews = biz.get("review_count")
    if reviews is not None:
        return _size_from(reviews), f"{reviews} reviews"
    site = max((int((s.get("data") or {}).get("count") or 0) for s in signals or [] if s["kind"] == "reviews"), default=0)
    if site:  # only when no independent source has a count (Google hides counts from logged-out visitors)
        return _size_from(site), f"{site} reviews (published on its website)"
    if biz.get("rating") is not None:
        return 2, "rated, review count unknown"
    return None, "no size signal"


def _timing(signals: list[dict] | None, now: datetime | None) -> tuple[int | None, str]:
    """Spec §10 age decay: <= 14 days 5, <= 45 days 4, <= 120 days 3. Older or undated: evidence only."""
    timing = [s for s in signals or [] if s["kind"] in TIMING_KINDS]
    if not timing:
        return None, "no buying signal found yet"
    now = now or datetime.now(timezone.utc)
    best: tuple[int, str] | None = None
    for s in timing:
        at = s.get("observed_at")
        until = (s.get("data") or {}).get("valid_through")
        if at is None or (until and str(until) < now.isoformat()):
            continue  # undated, or a job post past its closing date
        days = max(0, (now - at).days)
        value = 5 if days <= 14 else 4 if days <= 45 else 3 if days <= 120 else None
        if value and (best is None or value > best[0]):
            best = (value, f"{s['summary']} ({days} days ago)")
    if best:
        return best
    undated = any(s.get("observed_at") is None for s in timing)
    return None, f"{timing[0]['summary']} ({'undated' if undated else 'not recent'}, not scored)"


def score(biz: dict[str, Any], contacts: list[dict[str, Any]], keywords: list[str], *,
          need_signals: list[str] | None = None, exclusion: str | None = None,
          signals: list[dict] | None = None, now: datetime | None = None) -> ScoreResult:
    """`need_signals` comes from the search's niche profile; None keeps the default (website problems)."""
    need = _need(biz) if need_signals is None else _need_from_signals(biz, contacts, need_signals)
    fit = _fit(biz, keywords, exclusion)
    ai = biz.get("ai_fit") or {}
    if not exclusion and isinstance(ai.get("fit"), int) and (fit[0] is None or fit[0] < 5):
        fit = (ai["fit"], f"AI: {ai.get('reason', '')}".strip())  # rules were unsure; the AI read the business
    dims: dict[str, tuple[int | None, str]] = {
        "fit": fit, "need": need, "timing": _timing(signals, now),
        "reach": _reach(biz, contacts), "size": _size(biz, signals),
    }
    parts = {k: v[0] for k, v in dims.items()}
    reasons = {k: v[1] for k, v in dims.items()}

    def total_of(keys: list[str]) -> int:
        w = sum(WEIGHTS[k] for k in keys)
        return round(sum(parts[k] / 5 * WEIGHTS[k] for k in keys) / w * 100) if w else 0

    measured = [k for k, v in parts.items() if v is not None]
    total = total_of(measured)
    if parts["timing"] is not None:
        without = [k for k in measured if k != "timing"]
        if total_of(without) > total:  # a buying signal only ever adds (renormalisation could average it down)
            measured, total = without, total_of(without)
            parts["timing"] = None
            reasons["timing"] += " · kept as evidence, not scored: it would not raise this score"
    w_measured = sum(WEIGHTS[k] for k in measured)
    confidence = round(w_measured / 100, 2)
    tier = next((name for floor, name in TIERS if total >= floor), "low")
    return ScoreResult(total, parts, measured, confidence, tier, confidence < PROVISIONAL_BELOW, reasons)
