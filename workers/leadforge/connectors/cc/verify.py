"""Is a website's business in the searched area? Common Crawl gives country-wide candidates; only our own
crawl of the site can place it. Evidence, strongest first: a map location in its structured data (must be
inside the search circle, +1 km), a structured-data address naming the searched place, or a published
phone whose area code belongs to the searched city. Without any of these the site is not added."""

from __future__ import annotations

import math
import re
from urllib.parse import urlsplit

import phonenumbers
from phonenumbers import geocoder
from selectolax.parser import HTMLParser


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def _country_name(region: str | None) -> str:
    try:
        return geocoder.country_name_for_number(phonenumbers.example_number(region), "en").lower() if region else ""
    except Exception:  # noqa: BLE001 - unknown region: nothing to exclude
        return ""


def _place_words(params: dict) -> set[str]:
    """Parts of the place label, minus the country: "Clifton, Karachi, Pakistan" → {clifton, karachi}. The
    country name matched every mobile number (geocoded only to the country) and every address."""
    country = _country_name(str(params.get("country") or "").upper() or None)
    parts = {p.strip() for p in str(params.get("place_label") or "").lower().split(",")}
    return {p for p in parts if len(p) >= 3 and p != country}


_GENERIC_TITLES = {"home", "homepage", "home page", "welcome", "index", "main", "main page", "official website",
                   "official site", "untitled", "default", "coming soon"}


def _name(result, nodes: list[dict]) -> str | None:
    """Business name: structured data, then og:site_name, then the first non-generic title part, then the domain."""
    for n in nodes:
        if isinstance(n.get("name"), str) and n["name"].strip() and ("address" in n or "geo" in n or "telephone" in n):
            return n["name"].strip()[:200]
    tree = HTMLParser(result.home.html) if result.home else None
    if tree is not None:
        og = tree.css_first('meta[property="og:site_name"]')
        if og and (v := " ".join((og.attributes.get("content") or "").split())) and v.lower() not in _GENERIC_TITLES:
            return v[:200]
        if t := tree.css_first("title"):
            for part in re.split(r"\s+[|–—:-]\s+", " ".join(t.text().split())):
                if part.strip() and part.strip().lower() not in _GENERIC_TITLES:
                    return part.strip()[:200]
    host = (urlsplit(result.final_url or "").hostname or "").removeprefix("www.")
    return host or None


def in_area(result, params: dict) -> dict | None:
    nodes = list(_walk(result.extracted.jsonld))
    name = _name(result, nodes)
    if not name:
        return None
    place = _place_words(params)
    out = {"name": name, "lat": None, "lng": None, "address": None, "phone": None, "reason": ""}
    for n in nodes:
        geo = n.get("geo")
        if not isinstance(geo, dict):
            continue
        try:
            lat, lng = float(geo["latitude"]), float(geo["longitude"])
        except (TypeError, ValueError, KeyError):
            continue
        if _km(lat, lng, params["lat"], params["lng"]) > params["radius_km"] + 1:
            return None  # it says where it is, and that is elsewhere
        return {**out, "lat": lat, "lng": lng, "reason": "map location on its website"}
    for n in nodes:
        addr = n.get("address")
        text = " ".join(str(v) for v in addr.values()) if isinstance(addr, dict) else addr if isinstance(addr, str) else ""
        if text and any(p in text.lower() for p in place):
            return {**out, "address": text[:255], "reason": "address on its website"}
    region = str(params.get("country") or "").upper() or None
    for p in sorted(result.extracted.phones):
        try:
            where = geocoder.description_for_number(phonenumbers.parse(p, region), "en").lower()
        except phonenumbers.NumberParseException:
            continue
        hit = {w.strip() for w in re.split(r"[/,]", where) if w.strip()} & place
        if hit:
            return {**out, "phone": p, "reason": f"phone area code: {next(iter(hit)).title()}"}
    return None
