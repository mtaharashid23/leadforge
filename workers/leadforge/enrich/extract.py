"""Pull contact signals out of one HTML page. Pure function: no network, no I/O."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import phonenumbers
import tldextract
from selectolax.parser import HTMLParser

from leadforge.enrich import hiring

_TLD = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)  # bundled snapshot, never fetches

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
# The obfuscation token itself; whitespace around it is trimmed in _deobfuscate (a leading \s* in the
# regex is quadratic on long blank runs, a bounded one misses pretty-printed HTML).
_AT_RE = re.compile(r"[\[\(\{]\s{0,20}at\s{0,20}[\]\)\}]", re.I)
_DOT_RE = re.compile(r"[\[\(\{]\s{0,20}(?:dot|punkt)\s{0,20}[\]\)\}]", re.I)
_JUNK_EMAIL_PARTS = ("example.", "sentry", "wixpress", "@2x", "@3x", "u003e", "your@", "name@domain.")
_ASSET_EXT = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp", ".avif",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot", ".mp4", ".pdf",
)
_CONTACT_RE = re.compile(r"contact|about|team|impressum|kontakt|imprint|support", re.I)

_SOCIAL_HOSTS = {
    "facebook.com": "facebook", "fb.com": "facebook",
    "instagram.com": "instagram",
    "linkedin.com": "linkedin",
    "x.com": "x", "twitter.com": "x",
    "tiktok.com": "tiktok",
    "youtube.com": "youtube", "youtu.be": "youtube",
}
_SHARE_MARKERS = (
    "/sharer", "/share", "/intent", "/dialog", "/plugins", "/sharearticle", "/sharing",
    "/tr", "/login", "/signup", "/hashtag", "/embed", "/watch", "/search",
)
_WA_HOSTS = {"wa.me", "api.whatsapp.com", "web.whatsapp.com", "whatsapp.com", "www.whatsapp.com"}


@dataclass
class Extracted:
    emails: set[str] = field(default_factory=set)
    phones: set[str] = field(default_factory=set)
    whatsapp: set[str] = field(default_factory=set)
    socials: dict[str, str] = field(default_factory=dict)
    jsonld: list[dict] = field(default_factory=list)
    contact_links: list[str] = field(default_factory=list)
    careers_links: list[str] = field(default_factory=list)
    ats_boards: set[tuple[str, str]] = field(default_factory=set)

    def merge(self, other: "Extracted") -> None:
        self.emails |= other.emails
        self.phones |= other.phones
        self.whatsapp |= other.whatsapp
        for k, v in other.socials.items():
            self.socials.setdefault(k, v)
        self.jsonld.extend(other.jsonld)
        for u in other.contact_links:
            if u not in self.contact_links:
                self.contact_links.append(u)
        for u in other.careers_links:
            if u not in self.careers_links:
                self.careers_links.append(u)
        self.ats_boards |= other.ats_boards


def decode_cfemail(hexstr: str) -> str | None:
    """Cloudflare email protection: first byte is the XOR key for the rest."""
    h = hexstr.strip()
    try:
        key = int(h[:2], 16)
        return "".join(chr(int(h[i : i + 2], 16) ^ key) for i in range(2, len(h), 2))
    except ValueError:
        return None


def _clean_email(raw: str) -> str | None:
    e = unquote(raw).strip().strip(".,;:<>()[]\"' ").lower()
    if e.startswith("mailto:"):
        e = e[7:]
    e = e.split("?")[0].strip()
    if not EMAIL_RE.fullmatch(e):
        return None
    if any(p in e for p in _JUNK_EMAIL_PARTS) or e.endswith(_ASSET_EXT):
        return None
    return e


def _deobfuscate(text: str, token: re.Pattern, repl: str) -> str:
    """Replace "[at]" / "(dot)" tokens and the whitespace on both sides, in one linear pass."""
    out: list[str] = []
    last = 0
    for m in token.finditer(text):
        seg = text[last:m.start()]
        out.append((seg.lstrip() if out else seg).rstrip())
        out.append(repl)
        last = m.end()
    tail = text[last:]
    out.append(tail.lstrip() if out else tail)
    return "".join(out)


def _emails_in(text: str) -> set[str]:
    """Emails in visible text. The regex runs only on spans around the "@" signs (64 chars before: the
    longest legal local part; 255 after: the longest domain), overlapping spans merged: scanning a whole
    page made long runs of letters/digits quadratic and froze the worker on one site."""
    text = _deobfuscate(_deobfuscate(text, _AT_RE, "@"), _DOT_RE, ".")
    found: set[str] = set()
    spans: list[list[int]] = []
    at = text.find("@")
    while at != -1:
        lo, hi = max(0, at - 64), at + 256
        if text.find(".", at + 1, hi) == -1:  # no domain dot after this "@": cannot be an email
            at = text.find("@", at + 1)
            continue
        if spans and lo <= spans[-1][1]:
            spans[-1][1] = hi
        else:
            spans.append([lo, hi])
        at = text.find("@", at + 1)
    for lo, hi in spans:
        for m in EMAIL_RE.finditer(text, lo, min(hi, len(text))):
            if e := _clean_email(m.group()):
                found.add(e)
    return found


def _to_e164(raw: str, region: str | None) -> str | None:
    try:
        num = phonenumbers.parse(raw, region.upper() if region else None)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def _social(url: str) -> tuple[str, str] | None:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower()
    reg = _TLD(host)
    platform = _SOCIAL_HOSTS.get(f"{reg.domain}.{reg.suffix}")
    if not platform:
        return None
    path = parts.path.rstrip("/")
    low = path.lower()
    if not path or any(low == m or low.startswith(m + "/") or low.startswith(m + ".") for m in _SHARE_MARKERS):
        return None
    if platform == "linkedin" and not re.match(r"^/(company|school)/[^/]+", low):
        return None
    return platform, f"https://{host}{path}"


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _as_list(v):
    return v if isinstance(v, list) else [v]


def _whatsapp(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if host not in _WA_HOSTS:
        return None
    digits = None
    if host == "wa.me":
        m = re.fullmatch(r"/\+?(\d{6,15})", parts.path.rstrip("/"))
        digits = m.group(1) if m else None
    elif parts.path.rstrip("/") == "/send":
        vals = parse_qs(parts.query).get("phone", [])
        d = re.sub(r"\D", "", vals[0]) if vals else ""
        digits = d if 6 <= len(d) <= 15 else None
    if not digits:
        return None
    try:
        num = phonenumbers.parse("+" + digits, None)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):  # "possible" let through truncated numbers like +92329216
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def _same_site(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    ra, rb = _TLD(a).top_domain_under_public_suffix, _TLD(b).top_domain_under_public_suffix
    if ra and rb:
        return ra == rb
    return a.removeprefix("www.") == b.removeprefix("www.")  # unknown suffix (.test, IPs, localhost)


def extract(html: str, base_url: str, region: str | None) -> Extracted:
    out = Extracted()
    tree = HTMLParser(html or "")
    base_host = urlsplit(base_url).hostname or ""

    # JSON-LD first (scripts are stripped before text extraction).
    for node in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.text(strip=True))
        except (ValueError, TypeError):
            continue
        roots = data.get("@graph", [data]) if isinstance(data, dict) else data
        for item in _as_list(roots):
            if isinstance(item, dict):
                item.setdefault("_lf_page", base_url)  # the page it came from (resolves relative URLs later)
                out.jsonld.append(item)
        for d in _walk(data):
            for e in _as_list(d.get("email") or []):
                if isinstance(e, str) and (c := _clean_email(e)):
                    out.emails.add(c)
            for t in _as_list(d.get("telephone") or []):
                if isinstance(t, str) and (p := _to_e164(t, region)):
                    out.phones.add(p)
            for s in _as_list(d.get("sameAs") or []):
                if isinstance(s, str) and (soc := _social(s)):
                    out.socials.setdefault(*soc)

    # Links.
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        low = href.lower()
        if low.startswith("mailto:"):
            for part in href[7:].split("?")[0].split(","):
                if c := _clean_email(part):
                    out.emails.add(c)
        elif low.startswith("tel:"):
            if p := _to_e164(unquote(href[4:]).split(";")[0], region):
                out.phones.add(p)
        elif "email-protection#" in low:
            if (d := decode_cfemail(href.split("#", 1)[1])) and (c := _clean_email(d)):
                out.emails.add(c)
        elif wa := _whatsapp(href):
            out.whatsapp.add(wa)
        elif soc := _social(href):
            out.socials.setdefault(*soc)
        else:
            absolute = urljoin(base_url, href).split("#")[0]
            sp = urlsplit(absolute)
            same_site = sp.scheme in ("http", "https") and _same_site(sp.hostname or "", base_host)
            is_contact = same_site and (_CONTACT_RE.search(sp.path) or _CONTACT_RE.search(a.text() or ""))
            if board := hiring.ats_board(absolute):
                out.ats_boards.add(board)
            elif same_site and not is_contact and hiring.is_careers_link(sp.path, a.text() or ""):
                if absolute not in out.careers_links:  # contact links win: "Book a job" is a contact page
                    out.careers_links.append(absolute)
            elif (
                sp.scheme in ("http", "https")
                and _same_site(sp.hostname or "", base_host)
                and (_CONTACT_RE.search(sp.path) or _CONTACT_RE.search(a.text() or ""))
                and absolute not in out.contact_links
            ):
                out.contact_links.append(absolute)
    for node in tree.css("[data-cfemail]"):
        if (d := decode_cfemail(node.attributes.get("data-cfemail") or "")) and (c := _clean_email(d)):
            out.emails.add(c)

    # Visible text (scripts/styles removed).
    tree.strip_tags(["script", "style", "noscript", "template"])
    text = tree.body.text(separator=" ") if tree.body else tree.text(separator=" ")
    out.emails |= _emails_in(text)
    for m in phonenumbers.PhoneNumberMatcher(text, region.upper() if region else None):
        out.phones.add(phonenumbers.format_number(m.number, phonenumbers.PhoneNumberFormat.E164))
    return out
