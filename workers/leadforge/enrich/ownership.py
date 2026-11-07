"""Is the website still the business's own? (Phase 4 gate, live: four lapsed business domains had been
re-registered by casino/spam sites; LeadForge read "reviews" off them and called them "new websites".)

A site is treated as unrelated when it shows no sign of the business (its name's distinctive words or its
phone) AND either the crawl ended on another domain or the domain was registered within the last year.
A rebrand that redirects to a new domain, or a genuinely new site, still names the business and passes.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone

from selectolax.parser import HTMLParser

from leadforge.common.terms import FILLER
from leadforge.resolve import normalize

RECENT = timedelta(days=365)
_LEGAL = {"ltd", "limited", "llc", "inc", "pvt", "plc", "llp", "gmbh", "corp", "corporation", "sons", "brothers",
          "cafe", "coffee", "restaurant", "bar", "salon", "clinic", "studio", "accountants", "solutions", "technologies"}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def name_words(name: str | None) -> set[str]:
    """Distinctive words of a business name: "The Fika Cafe Ltd" → {"fika"}."""
    return {w for w in re.findall(r"[a-z0-9]+", _fold(name or "")) if len(w) >= 3 and w not in FILLER and w not in _LEGAL}


def mentions_business(html: str | None, name: str | None, phone: str | None, site_phones: set[str]) -> bool:
    if phone and phone in site_phones:
        return True
    words = name_words(name)
    if not words or not html:
        return not words  # a name with nothing distinctive cannot be checked: give it the benefit of the doubt
    tree = HTMLParser(html)
    tree.strip_tags(["script", "style", "noscript", "template"])
    title = tree.css_first("title")
    text = _fold(" ".join([title.text() if title else "", (tree.body or tree.root).text(separator=" ") if (tree.body or tree.root) else ""]))
    compact = re.sub(r"[^a-z0-9]", "", text)
    # joined-up text ("bloomandwild") only for longer words: "ace" would be found inside "place"
    return any(re.search(rf"\b{re.escape(w)}", text) or (len(w) >= 5 and w in compact) for w in words)


def _trusted_phone(business: dict) -> str | None:
    """The lead's phone unless it came from its website (then it proves nothing about the website)."""
    src = ((business.get("provenance") or {}).get("phone_e164") or {}).get("source")
    return business.get("phone_e164") if src not in ("website", None) else None


def proves_business(result, business: dict) -> bool:
    """This crawl reached the site AND it names the business (a distinctive name word) or shows its
    map-listing phone. Gate check (2026-11-07): 15 of 18 such "new website" signals were true; the misses
    (a casino keeping the old name, a "brand revival" mockup, an aggregator) also copy the name and even the
    phone, so new_domain is shown as evidence and does not score (signals.TIMING_KINDS)."""
    if result.status != "ok" or result.home is None:
        return False
    phone = _trusted_phone(business)
    if not name_words(business.get("name")):
        return bool(phone and phone in result.extracted.phones)
    return mentions_business(result.home.html, business.get("name"), phone, result.extracted.phones)


def unrelated_reason(result, business: dict, registered_at: datetime | None, now: datetime | None = None) -> str | None:
    """Why the crawled site is not the business's own, or None when it is (or cannot be told)."""
    if result.status != "ok" or result.home is None:
        return None
    lead_domain = business.get("domain") or normalize.domain(business.get("website"))
    final_domain = normalize.domain(result.final_url)
    moved = bool(lead_domain and final_domain and final_domain != lead_domain)
    now = now or datetime.now(timezone.utc)
    fresh = registered_at is not None and timedelta(0) <= now - registered_at <= RECENT
    if not (moved or fresh):
        return None
    # a phone that came from this very website proves nothing (live: Fika Cafe's "phone" was the casino's)
    if mentions_business(result.home.html, business.get("name"), _trusted_phone(business), result.extracted.phones):
        return None
    if moved:
        return f"the website now leads to {final_domain}, which does not mention the business"
    return "the domain was registered again recently and the site does not mention the business"
