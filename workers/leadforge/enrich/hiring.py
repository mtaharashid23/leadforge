"""Hiring signals (spec §10 Timing, §4.2 jobs_signals): from the business's own website only.

1. JobPosting JSON-LD on any crawled page (dated by datePosted; expired posts skipped).
2. A careers/jobs page the crawler found, when it lists at least one role and says hiring/apply (undated).
3. A public ATS job board linked from the site (Greenhouse, Lever, Ashby, Workable): their public JSON is
   meant for embedding job lists on company sites; one request per board, dated by the newest posting.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from selectolax.parser import HTMLParser

from leadforge.common.http import USER_AGENT

# "job" alone is not a careers word ("Book a job", "Request a job" are contact pages on trades sites).
_WORDS = (r"careers?|jobs|vacanc(?:y|ies)|hiring|join-?us|join-?our-?team|work-?with-?us|karriere|stellen(?:angebote)?"
          r"|emplois?|carri[eè]res?|empleos?|trabaja-con-nosotros|kariyer|is-ilanlari|naukri(?:yan)?")
_CAREERS_PATH = re.compile(rf"(?:^|[/_-])(?:{_WORDS})(?:$|[/_.-])", re.I)
_CAREERS_TEXT = re.compile(rf"\b(?:{_WORDS})\b|وظائف|توظيف|ملازمت|نوکری|نوكري", re.I)

# A careers page counts only when it LISTS a role. Gate check (2026-11-07): culture pages ("Join our team",
# "Explore opportunities", "Apply now"), form-only pages and "our jobs are on LinkedIn" pages said "hiring"
# for 10 of 16 sampled careers signals. Now: a short heading/list/link text that names a job title, plus a
# hiring or apply phrase on the page, and no "no vacancies" text.
_HIRING = re.compile(r"we(?:'|’)?re hiring|we are hiring|now hiring|join our team|open positions|open roles|current openings"
                     r"|job openings|(?:current|job|open) vacancies|vacancies available|we(?:'|’)?re looking for|apply"
                     r"|ملازمت|نوکری|وظائف شاغرة|انضم إلى فريقنا|قدم الآن", re.I)
_NOT_HIRING = re.compile(r"no (?:open |current )?(?:positions|openings|vacancies|roles)|not (?:currently )?hiring|no jobs"
                         r"|(?:jobs|vacancies|openings) (?:are )?(?:posted|listed|advertised) on", re.I)
_ROLE = re.compile(
    r"\b(?:manager|engineer|developer|programmer|designer|architect|analyst|accountant|bookkeeper|auditor|chef|cook"
    r"|cashier|barista|waiter|waitress|bartender|server|host(?:ess)?|kitchen porter|dishwasher|driver|courier|rider"
    r"|technician|mechanic|electrician|plumber|welder|carpenter|painter|operator|assistant|receptionist|secretary"
    r"|administrator|officer|executive|associate|specialist|consultant|coordinator|supervisor|director|head of"
    r"|representative|recruiter|intern|trainee|apprentice|nurse|doctor|dentist|hygienist|pharmacist"
    r"|therapist|teacher|tutor|instructor|trainer|stylist|beautician|cleaner|housekeeper|security guard|clerk|tailor|seamstress"
    r"|crew member|team member|sales ?(?:person|man|woman|rep))$", re.I)  # the title ENDS with the role, singular
_ROLE_TAGS = "h1, h2, h3, h4, h5, h6, li, a, td, dt, strong, b"
# A title is the part before a location/department/note: "QA Specialist – Mobile Apps", "Tax Manager (Private client)"
_TITLE_SPLIT = re.compile(r"\s+[–—-]\s+|[(:|/,]")
# Said only when a page has a single role: "Fitness trainer" alone in a benefits list is not an opening.
_EXPLICIT = re.compile(r"we(?:'|’)?re hiring|we are hiring|now hiring|open positions|open roles|current openings|job openings"
                       r"|(?:current|job|open) vacancies|vacancies available|وظائف شاغرة", re.I)


# Third gate pass: closed cards ("No longer accepting applications"), closed banners ("Summer Internships
# Closed"), roles listed under a benefits heading ("Fitness trainer"), banner lead-ins and sentence fragments.
_CLOSED_PAGE = re.compile(r"\b(?:internships?|applications|hiring|recruitment|positions?|vacanc(?:y|ies)|openings?)"
                          r" (?:are |is |now |currently )?closed\b", re.I)
_CLOSED_CARD = re.compile(r"no longer accepting|applications? (?:are )?closed|position (?:has been )?filled|\bexpired\b", re.I)
_NOT_ROLES_SECTION = re.compile(r"benefit|perk|why (?:work|join)|what we offer|our (?:culture|values)|life at", re.I)
_LEAD_IN = re.compile(r"^(?:we(?:'|’)?re hiring|we are hiring|now hiring|hiring|vacancy|opening)\b[\s:!-]*", re.I)
_NOT_TITLE_START = {"as", "for", "with", "to", "and", "or", "preferably", "like", "a", "an", "our", "your", "if"}


def _title(text: str) -> str | None:
    """The job title in a heading/list/link text, or None: "Barista – Clifton" → "Barista"; "Manchester
    Accountants" (a service), "Crew-to-manager pathways", "Internships and placements" → None."""
    for part in _TITLE_SPLIT.split(text):
        part = _LEAD_IN.sub("", part.strip(" .!?*•·")).strip()
        words = part.split()
        if not words or not words[0][:1].isupper() or words[0].lower() in _NOT_TITLE_START:
            continue  # "preferably as PHP Developer" is a fragment of a requirement, not a title
        if len(words) <= 6 and _ROLE.search(part):
            return part
    return None


_PERKS_CLASS = re.compile(r"benefit|perk|testimonial|team-?member|people", re.I)


def _in_perks_card(node) -> bool:
    """Inside a card the page itself calls a benefit/perk/testimonial (live: Arbisoft's "Fitness trainer"
    sat in a `benefitItemCard`)."""
    for _ in range(4):
        node = node.parent
        if node is None:
            return False
        if _PERKS_CLASS.search(node.attributes.get("class") or ""):
            return True
    return False


def _closed_card(node) -> bool:
    """The role's own card says it is closed (up to three levels up, while the card stays small)."""
    for _ in range(3):
        node = node.parent
        if node is None:
            return False
        if len(node.css("h1, h2, h3, h4, h5, h6, li")) > 1:
            return False  # this is the list of cards, not the role's own card
        text = node.text(separator=" ")
        if len(text) > 600:
            return False
        if _CLOSED_CARD.search(text):
            return True
    return False

_ATS = (
    ("greenhouse", re.compile(r"^(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io$")),
    ("lever", re.compile(r"^jobs\.lever\.co$")),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com$")),
    ("workable", re.compile(r"^apply\.workable\.com$")),
)
_ATS_API = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}",
}
_ATS_BOARD = {  # the public page a person opens (evidence link), not the JSON endpoint
    "greenhouse": "https://boards.greenhouse.io/{slug}",
    "lever": "https://jobs.lever.co/{slug}",
    "ashby": "https://jobs.ashbyhq.com/{slug}",
    "workable": "https://apply.workable.com/{slug}/",
}
_ATS_NAME = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable"}
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
TIMEOUT = 10.0


def is_careers_link(path: str, text: str) -> bool:
    return bool(_CAREERS_PATH.search(path) or _CAREERS_TEXT.search(text or ""))


def ats_board(url: str) -> tuple[str, str] | None:
    sp = urlsplit(url)
    host = (sp.hostname or "").lower()
    for provider, pattern in _ATS:
        if pattern.match(host):
            slug = (parse_qs(sp.query).get("for") or [""])[0] if sp.path.startswith("/embed") else sp.path.strip("/").split("/")[0]
            return (provider, slug) if _SLUG.match(slug or "") else None
    return None


def _date(value: Any) -> datetime | None:
    """ISO date/datetime or epoch milliseconds → aware UTC datetime."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        d = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def safe_url(url: Any, base: str | None) -> str | None:
    """Absolute http(s) URL or None: evidence links are rendered as links in the app."""
    if not isinstance(url, str) or not url.strip():
        return None
    absolute = urljoin(base or "", url.strip())
    return absolute if urlsplit(absolute).scheme in ("http", "https") and urlsplit(absolute).hostname else None


def listed_roles(tree: HTMLParser) -> list[str]:
    """Short heading/list/link texts that name a job title ("Senior Flutter Developer", "Barista – Clifton")."""
    roles: list[str] = []
    section = ""  # the nearest heading above, in document order
    for node in tree.css(_ROLE_TAGS):
        t = " ".join(node.text(separator=" ").split())
        if node.tag in ("h1", "h2", "h3"):  # section headings; h4-h6 are usually card titles
            section = t
        if (_NOT_ROLES_SECTION.search(section) and node.tag not in ("h1", "h2")) or _in_perks_card(node):
            continue
        if 3 <= len(t) <= 80 and (title := _title(t)) and title.lower() not in {r.lower() for r in roles} and not _closed_card(node):
            roles.append(title)
    return roles


def careers_signal(url: str, html: str) -> dict | None:
    tree = HTMLParser(html or "")
    tree.strip_tags(["script", "style", "noscript", "template", "nav", "header", "footer"])
    text = " ".join((tree.body or tree.root).text(separator=" ").split()) if (tree.body or tree.root) else ""
    if not text or _NOT_HIRING.search(text) or _CLOSED_PAGE.search(text) or not _HIRING.search(text):
        return None
    roles = listed_roles(tree)
    if not roles or (len(roles) == 1 and not _EXPLICIT.search(text)):
        return None
    shown = ", ".join(r[:60] for r in roles[:3])
    return {"source": "site", "key": url, "summary": f"Careers page lists open roles: {shown}"[:255], "observed_at": None,
            "evidence_url": url, "data": {"roles": roles[:10]}}


def fetch_board(provider: str, slug: str, *, transport: httpx.BaseTransport | None = None) -> dict | None:
    """Open roles on a public ATS board, or None (no roles, gone, private, unreachable)."""
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT, follow_redirects=False,
                          headers={"User-Agent": USER_AGENT, "Accept": "application/json"}) as c:
            resp = c.get(_ATS_API[provider].format(slug=slug))
        if resp.status_code != 200:
            return None
        body = resp.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    # Shapes vary and boards change: anything unexpected means "no signal", never an exception.
    # Only first-published dates count; "updated" would make an old posting edited last week look fresh.
    if provider == "lever":
        rows, title_key, date_keys = (body if isinstance(body, list) else []), "text", ("createdAt",)
    else:
        rows = body.get("jobs") if isinstance(body, dict) else None
        title_key = "title"
        date_keys = {"greenhouse": ("first_published",), "ashby": ("publishedAt", "publishedDate"),
                     "workable": ("published_on", "published")}[provider]
    jobs = []
    for j in rows if isinstance(rows, list) else []:
        if isinstance(j, dict) and isinstance(j.get(title_key), str) and j[title_key].strip():
            jobs.append((j[title_key].strip(), next((d for k in date_keys if (d := _date(j.get(k)))), None)))
    if not jobs:
        return None
    dated = [d for _, d in jobs if d]
    return {"count": len(jobs), "newest": max(dated) if dated else None, "titles": [t for t, _ in jobs][:5],
            "board_url": _ATS_BOARD[provider].format(slug=slug)}


def _postings(jsonld: list[dict], now: datetime) -> list[dict]:
    out: list[dict] = []
    for item in jsonld:
        types = item.get("@type")
        if "JobPosting" not in (types if isinstance(types, list) else [types]):
            continue
        title = str(item.get("title") or "").strip()
        until = _date(item.get("validThrough"))
        if not title or (until and until < now):
            continue
        posted = _date(item.get("datePosted"))
        page = item.get("_lf_page")
        url = safe_url(item.get("url"), page) or safe_url(page, None)
        # The key leaves the date out: sites that print "today" as datePosted on every render would
        # otherwise add a fresh row per crawl (record() keeps the earliest date for a key).
        out.append({"source": "site", "key": f"jobposting:{url or ''}:{title.lower()}",
                    "summary": f"Hiring: {title[:200]}", "observed_at": posted, "evidence_url": url,
                    "data": {"title": title, "valid_through": until.isoformat() if until else None}})
    return out


def from_extracted(ex, careers: tuple[str, str] | None, *, transport: httpx.BaseTransport | None = None,
                   now: datetime | None = None) -> list[dict]:
    """Hiring signals from one crawl's extracted data (and its careers page, if one was opened)."""
    now = now or datetime.now(timezone.utc)
    found = _postings(ex.jsonld, now)
    if careers and (sig := careers_signal(*careers)):
        found.append(sig)
    for provider, slug in sorted(ex.ats_boards):
        board = fetch_board(provider, slug, transport=transport)
        if not board:
            continue
        n = board["count"]
        titles = ", ".join(board["titles"][:3])
        found.append({"source": f"ats:{provider}", "key": f"{provider}:{slug}",
                      "summary": f"Hiring: {n} open role{'s' if n != 1 else ''} on {_ATS_NAME[provider]} ({titles})",
                      "observed_at": board["newest"], "evidence_url": board["board_url"],
                      "data": {"count": n, "titles": board["titles"]}})
    seen: set[str] = set()
    return [s for s in found if not (s["key"] in seen or seen.add(s["key"]))]


def from_crawl(result, *, transport: httpx.BaseTransport | None = None, now: datetime | None = None) -> list[dict]:
    return from_extracted(result.extracted, result.careers, transport=transport, now=now)
