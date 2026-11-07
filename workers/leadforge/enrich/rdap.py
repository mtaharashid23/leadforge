"""Domain registration date from public RDAP (the standard successor of WHOIS), for the "new website"
signal. rdap.org redirects to the registry's own RDAP server. One request per domain, cached for 180
days (errors for 7), never raises: registries without RDAP (e.g. .pk) simply give no date."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from leadforge.common.http import USER_AGENT

BOOTSTRAP = "https://rdap.org/domain/{domain}"
TIMEOUT = 10.0
FRESH_DAYS = 180
ERROR_RETRY_DAYS = 7
DEFAULT_TRANSPORT: httpx.BaseTransport | None = None  # tests set a fake one so they never reach the internet


def _parse_date(value) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def registered_at(conn, domain: str, *, transport: httpx.BaseTransport | None = None) -> datetime | None:
    domain = (domain or "").strip().lower().removeprefix("www.")
    if not domain or "." not in domain or len(domain) > 255:
        return None
    row = conn.execute(
        """SELECT registered_at FROM domain_registrations WHERE domain = %s
              AND fetched_at > now() - make_interval(days => CASE WHEN status = 'error' THEN %s ELSE %s END)""",
        (domain, ERROR_RETRY_DAYS, FRESH_DAYS),
    ).fetchone()
    if row is not None:
        return row["registered_at"]

    url, status, when = BOOTSTRAP.format(domain=domain), "unknown", None
    try:
        with httpx.Client(transport=transport or DEFAULT_TRANSPORT, timeout=TIMEOUT, follow_redirects=True, max_redirects=3,
                          headers={"User-Agent": USER_AGENT, "Accept": "application/rdap+json, application/json"}) as c:
            resp = c.get(url)
        url = str(resp.url)
        if resp.status_code == 200:
            body = resp.json()
            events = body.get("events") if isinstance(body, dict) else None
            for e in events if isinstance(events, list) else []:
                if isinstance(e, dict) and e.get("eventAction") == "registration":
                    when = _parse_date(e.get("eventDate"))
            status = "ok" if when else "unknown"
        elif resp.status_code >= 500 or resp.status_code == 429:
            status = "error"
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        status = "error"
    conn.execute(
        """INSERT INTO domain_registrations (domain, registered_at, status, source_url, fetched_at) VALUES (%s, %s, %s, %s, now())
           ON CONFLICT (domain) DO UPDATE SET registered_at = EXCLUDED.registered_at, status = EXCLUDED.status,
               source_url = EXCLUDED.source_url, fetched_at = now()""",
        (domain, when, status, url),
    )
    return when
