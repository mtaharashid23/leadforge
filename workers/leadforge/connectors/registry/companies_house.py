"""Companies House (UK) public data API, with the user's own free key (COMPANIES_HOUSE_API_KEY).

The key is the HTTP Basic user name with an empty password. Limit: 600 requests per 5 minutes per key,
so calls are spaced at least MIN_INTERVAL apart and a 429 defers the job. A lead is tied to a company
only when the names are the same once legal suffixes are dropped AND the registered office is at the
lead's postcode, in its postcode district, or in its town; two equally good companies are left
unmatched (precision first). A dissolved company is never matched as the business; only when no live
company fits and exactly one dissolved company has the same name at the lead's exact postcode is the
lead marked "dissolved" (its listing is probably out of date). SIC descriptions: Companies House
api-enumerations (sic_codes.json)."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path

import httpx

from leadforge.common.http import USER_AGENT
from leadforge.connectors.registry import KeyRejected, Lookup, RateLimited

API = "https://api.company-information.service.gov.uk"
PUBLIC_PAGE = "https://find-and-update.company-information.service.gov.uk/company/{number}"
TIMEOUT = 15.0
MIN_INTERVAL = 0.55  # 600 per 5 minutes = one per 0.5 s; a little slower to stay clear of the limit
SEARCH_SIZE = 20
DEFAULT_TRANSPORT: httpx.BaseTransport | None = None  # tests set a fake one so they never reach the internet

_GONE = {"dissolved", "converted-closed", "closed", "removed"}
_SUFFIXES = {"ltd", "limited", "plc", "llp", "lp", "cic", "cio", "co", "company", "the", "and", "uk"}
_NATIONS = {"united kingdom", "uk", "great britain", "england", "scotland", "wales", "northern ireland", "gb"}
_POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b", re.I)

_lock = threading.Lock()
_last_call = 0.0


def api_key() -> str | None:
    return (os.environ.get("COMPANIES_HOUSE_API_KEY") or "").strip() or None


@lru_cache(maxsize=1)
def _sic_labels() -> dict[str, str]:
    return json.loads((Path(__file__).with_name("sic_codes.json")).read_text(encoding="utf-8"))


def norm_name(name: str | None) -> tuple[str, ...]:
    """"The Flower Shop (Leeds) Ltd" and "FLOWER SHOP LEEDS LIMITED" → ("flower", "shop", "leeds")."""
    text = (name or "").lower().replace("&", " and ").replace("'", "").replace("’", "")
    return tuple(w for w in re.findall(r"[a-z0-9]+", text) if w not in _SUFFIXES)


def postcode(text: str | None) -> tuple[str, str] | None:
    """(outward, full) UK postcode in an address: "LS1 6AW" → ("LS1", "LS1 6AW")."""
    m = _POSTCODE.search(text or "")
    return (m.group(1).upper(), f"{m.group(1)} {m.group(2)}".upper()) if m else None


def _towns(business: dict, params: dict) -> set[str]:
    """Town words a registered office may name: parts of the lead's address and of the searched place."""
    parts = [*str(business.get("address") or "").split(","), *str(params.get("place_label") or "").split(",")]
    out = set()
    for p in parts:
        w = " ".join(_POSTCODE.sub(" ", p).lower().split())
        if len(w) >= 3 and not any(ch.isdigit() for ch in w) and w not in _NATIONS:
            out.add(w)
    return out


def _address_text(addr: dict | None) -> str:
    if not isinstance(addr, dict):
        return ""
    keys = ("care_of", "premises", "address_line_1", "address_line_2", "locality", "region", "postal_code", "country")
    return ", ".join(str(addr[k]).strip() for k in keys if addr.get(k) and str(addr[k]).strip())


def _closeness(item: dict, lead_pc: tuple[str, str] | None, towns: set[str]) -> tuple[int, str] | None:
    addr = item.get("address") if isinstance(item.get("address"), dict) else {}
    pc = postcode(addr.get("postal_code") or item.get("address_snippet"))
    if lead_pc and pc:
        if pc[1] == lead_pc[1]:
            return 3, "same postcode"
        if pc[0] == lead_pc[0]:
            return 2, "same postcode district"
    locality = " ".join(str(addr.get("locality") or "").lower().split())
    if locality and locality in towns:
        return 1, f"registered office in {locality.title()}"
    return None


def pick(business: dict, params: dict, items: list) -> tuple[str, dict | None, str | None]:
    """(outcome, item, reason) for one lead against search results."""
    want = norm_name(business.get("name"))
    if not want or max(len(w) for w in want) < 3:
        return "no_match", None, None
    lead_pc, towns = postcode(business.get("address")), _towns(business, params)
    scored, gone = [], []
    for it in items:
        if not isinstance(it, dict) or norm_name(it.get("title")) != want:
            continue
        c = _closeness(it, lead_pc, towns)
        if not c:
            continue
        if str(it.get("company_status") or "").lower() in _GONE:
            if c[0] == 3:  # same name at the lead's exact postcode
                gone.append(it)
        else:
            scored.append((c[0], c[1], it))
    if not scored:
        if len({g.get("company_number") for g in gone}) == 1:
            return "dissolved", gone[0], "same postcode"
        return "no_match", None, None
    best = max(s[0] for s in scored)
    top = [s for s in scored if s[0] == best]
    if len({s[2].get("company_number") for s in top}) > 1:
        return "ambiguous", None, None
    return "matched", top[0][2], top[0][1]


class CompaniesHouse:
    name = "companies_house"

    def __init__(self, key: str | None = None, *, transport: httpx.BaseTransport | None = None):
        self._key = key or api_key()
        self._transport = transport or DEFAULT_TRANSPORT

    def _get(self, path: str, params: dict | None = None) -> dict | None:
        global _last_call
        with _lock:
            wait = MIN_INTERVAL - (time.monotonic() - _last_call)
            if wait > 0:
                time.sleep(wait)
            _last_call = time.monotonic()
        with httpx.Client(transport=self._transport, timeout=TIMEOUT, auth=(self._key or "", ""),
                          headers={"User-Agent": USER_AGENT, "Accept": "application/json"}) as c:
            resp = c.get(API + path, params=params)
        if resp.status_code == 429:
            raise RateLimited("companies house rate limit")
        if resp.status_code in (401, 403):
            raise KeyRejected(f"companies house refused the key (HTTP {resp.status_code})")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()  # 5xx: the job is retried with backoff
        body = resp.json()
        return body if isinstance(body, dict) else None

    def lookup(self, business: dict, params: dict) -> Lookup:
        found = self._get("/search/companies", {"q": business["name"][:160], "items_per_page": SEARCH_SIZE}) or {}
        items = found.get("items") if isinstance(found.get("items"), list) else []
        outcome, item, reason = pick(business, params, items)
        if outcome not in ("matched", "dissolved"):
            return Lookup(outcome=outcome)
        number = str(item["company_number"])
        profile = self._get(f"/company/{number}") or {}
        labels = _sic_labels()
        sic = [{"code": str(s), "label": labels.get(str(s))} for s in profile.get("sic_codes") or [] if str(s).strip()]
        return Lookup(
            outcome=outcome, company_number=number, ceased_on=profile.get("date_of_cessation") or item.get("date_of_cessation"),
            legal_name=str(profile.get("company_name") or item.get("title") or "")[:255] or None,
            company_status=str(profile.get("company_status") or item.get("company_status") or "")[:32] or None,
            company_type=str(profile.get("type") or item.get("company_type") or "")[:64] or None,
            incorporated_on=profile.get("date_of_creation") or item.get("date_of_creation"),
            sic_codes=sic,
            registered_address=_address_text(profile.get("registered_office_address") or item.get("address")) or None,
            match_reason=reason, source_url=PUBLIC_PAGE.format(number=number),
        )
