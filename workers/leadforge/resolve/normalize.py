"""Normalisation used for matching and storage (spec §7 stage 1, §9)."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

import phonenumbers
import tldextract

_extract = tldextract.TLDExtract(suffix_list_urls=())  # offline snapshot; never fetches

# Hosts that are platforms, not the business's own site: never use them as a matching key.
PLATFORM_DOMAINS = frozenset({
    "facebook.com", "fb.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "tiktok.com", "youtube.com",
    "wa.me", "whatsapp.com", "linktr.ee", "google.com", "goo.gl", "g.page", "business.site", "sites.google.com",
    "blogspot.com", "wordpress.com", "wixsite.com", "yelp.com", "tripadvisor.com", "foursquare.com", "bit.ly",
})

_LEGAL = re.compile(r"\b(pvt|private|ltd|limited|llc|inc|co|corp|corporation|gmbh|plc|llp|smc)\b\.?", re.I)


def phone_e164(raw: str | None, region: str | None) -> str | None:
    if not raw:
        return None
    try:
        num = phonenumbers.parse(raw, (region or "").upper() or None)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def domain(url: str | None) -> str | None:
    """Registrable domain (eTLD+1) of a business website, or None for platforms/invalid URLs."""
    if not url or " " in url.strip():
        return None
    candidate = url if "://" in url else f"http://{url}"
    host = (urlsplit(candidate).hostname or "").lower().rstrip(".")
    if not host or "." not in host:
        return None
    ext = _extract(host)
    reg = ext.top_domain_under_public_suffix if hasattr(ext, "top_domain_under_public_suffix") else ext.registered_domain
    reg = reg or host
    if reg in PLATFORM_DOMAINS or any(host == d or host.endswith("." + d) for d in PLATFORM_DOMAINS):
        return None
    return reg


def name_norm(name: str) -> str:
    s = unicodedata.normalize("NFKC", name or "").lower()
    s = re.sub(r"[()\[\]{}]", " ", s)
    s = _LEGAL.sub(" ", s)
    s = re.sub(r"[^\w\s&'-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_SOCIAL_HOSTS = {"facebook.com": "facebook", "fb.com": "facebook", "instagram.com": "instagram", "linkedin.com": "linkedin",
                 "twitter.com": "x", "x.com": "x", "tiktok.com": "tiktok", "youtube.com": "youtube"}


def platform_contact(url: str | None, region: str | None) -> tuple[str, str | None, str] | None:
    """If a listing's "website" is really a WhatsApp or social link, return (kind, label, value)."""
    if not url:
        return None
    candidate = url if "://" in url else f"http://{url}"
    sp = urlsplit(candidate)
    host = (sp.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host in ("wa.me", "api.whatsapp.com", "whatsapp.com"):
        digits = re.sub(r"\D", "", sp.path) or re.sub(r"\D", "", (sp.query.split("phone=")[1] if "phone=" in sp.query else ""))
        number = phone_e164("+" + digits, region) if digits else None
        return ("whatsapp", None, number) if number else None
    for h, label in _SOCIAL_HOSTS.items():
        if host == h or host.endswith("." + h):
            return ("social", label, candidate)
    return None
