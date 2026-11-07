"""enrich.site: crawl a business website for contacts, then rescore (spec §7 stages 3–4)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from urllib.parse import urlsplit

from leadforge import signals
from leadforge.enrich import audit, fingerprint, hiring, rdap, reviews, tech
from leadforge.enrich.crawl import crawl_site
from leadforge.jobs.common import queue_verify
from leadforge.resolve import normalize
from leadforge.resolve.merge import add_contact, is_suppressed
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load, rescore
from leadforge.jobs import enrich_verify
from leadforge.verify import dns

log = logging.getLogger(__name__)

# Role mailboxes guessed when a site publishes no email (spec §7 stage 6, §23.8: role addresses only).
GUESS_LOCALS = ("info", "contact")

_STATUS = {"ok": "done", "robots_disallowed": "skipped", "not_html": "skipped", "unreachable": "failed", "blocked": "failed"}


def _best_email(emails: set[str], domain: str | None) -> str | None:
    if not emails:
        return None
    ranked = sorted(emails, key=lambda e: (0 if domain and e.endswith("@" + domain) else 1,
                                           0 if e.split("@")[0] in ("info", "contact", "hello", "sales", "office") else 1, e))
    return ranked[0]


def _known_email(conn, business_id: int) -> bool:
    return conn.execute("SELECT 1 FROM business_contacts WHERE business_id = %s AND kind = 'email' AND origin = 'published'",
                        (business_id,)).fetchone() is not None


def _accepts_mail(conn, domain: str) -> bool:
    """Only guess when DNS says the domain takes mail at all (no point guessing for a null-MX domain)."""
    try:
        return dns.cached_profile(conn, domain, enrich_verify.get_resolver()).accepts_mail
    except dns.LookupFailed:
        return False


@handler("enrich.site")
def enrich_site(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    # A weekly watch re-check (Phase 4 Task 5) is not tied to a search: the payload names the search whose
    # params (country, keywords, profile) it borrows, without reopening that finished search.
    search_id = job.search_id or int(job.payload["search_id"])
    linked = job.search_id is not None
    search = load(conn, search_id, job.workspace_id)
    p = search["params"]
    biz = conn.execute("SELECT * FROM businesses WHERE id = %s AND workspace_id = %s",
                       (job.payload["business_id"], job.workspace_id)).fetchone()
    if biz is None or biz["status"] == "suppressed":
        return  # deleted or marked do-not-contact meanwhile
    if not biz["website"]:
        conn.execute("UPDATE businesses SET enrich_status='skipped', enrich_note='no website', updated_at=now() WHERE id=%s", (biz["id"],))
        return

    result = crawl_site(biz["website"], p["country"])
    ctx.heartbeat()
    # Hiring signals from the same crawl (+ one request per public ATS board it links to), before the write.
    # Fail soft: a surprise here must never cost the lead its emails, phones and audit.
    hiring_found: list[dict] | None = None
    if result.status == "ok":
        try:
            hiring_found = hiring.from_crawl(result)
        except Exception:  # noqa: BLE001
            log.warning("hiring check failed for business %s", biz["id"], exc_info=True)
    ctx.heartbeat()
    ex = result.extracted
    src_url = result.final_url or biz["website"]
    ws = job.workspace_id
    ex.emails = {e for e in ex.emails if not is_suppressed(conn, ws, [("email", e)])}
    ex.phones = {n for n in ex.phones if not is_suppressed(conn, ws, [("phone", n)])}
    ex.whatsapp = {n for n in ex.whatsapp if not is_suppressed(conn, ws, [("phone", n)])}

    tech_found: list[dict] = []
    site_audit: dict | None = None
    if result.status == "ok" and result.home is not None:
        home = result.home
        tech_found = tech.detect(home.html, home.headers, home.cookies)
        host = urlsplit(src_url).hostname or ""
        tls = audit.tls_info(host) if src_url.startswith("https://") and host else None
        site_audit = audit.audit(home.html, final_url=src_url, ttfb_ms=home.ttfb_ms, page_bytes=home.page_bytes,
                                 tls=tls, tech_found=tech_found)
        ctx.heartbeat()

    guesses: list[str] = []
    site_domain = biz["domain"] or normalize.domain(biz["website"])
    try:  # warm the RDAP cache outside the write (one public request per domain, cached 180 days)
        rdap.registered_at(conn, site_domain or "")
    except Exception:  # noqa: BLE001 - a registry hiccup must not cost the lead its contacts
        log.warning("rdap lookup failed for %s", site_domain, exc_info=True)
    if result.status == "ok" and not ex.emails and site_domain and not _known_email(conn, biz["id"]) and _accepts_mail(conn, site_domain):
        guesses = [g for g in (f"{loc}@{site_domain}" for loc in GUESS_LOCALS) if not is_suppressed(conn, ws, [("email", g)])]

    with conn.transaction():
        for email in guesses:
            add_contact(conn, biz["id"], "email", email, "guess", source_url=None, origin="guessed")
        for email in sorted(ex.emails):
            add_contact(conn, biz["id"], "email", email, "website", source_url=src_url)
        for phone in sorted(ex.phones):
            add_contact(conn, biz["id"], "phone", phone, "website", source_url=src_url)
        for wa in sorted(ex.whatsapp):
            add_contact(conn, biz["id"], "whatsapp", wa, "website", source_url=src_url)
        for network, url in sorted(ex.socials.items()):
            add_contact(conn, biz["id"], "social", url, "website", label=network, source_url=src_url)

        # Website change detection: compare with the previous crawl. Refused/blocked/not-HTML is not "offline".
        if result.status in ("ok", "unreachable"):
            new_fp = fingerprint.make(result.status == "ok", result.home.html if result.home else None, tech_found,
                                      site_audit, ex.emails, ex.phones)
            changes, stored = fingerprint.diff(biz["site_fingerprint"], new_fp)
            conn.execute("UPDATE businesses SET site_fingerprint = %s WHERE id = %s", (json.dumps(stored), biz["id"]))
            if changes:
                signals.record(conn, ws, biz["id"], "site_changed", "watch", key=f"change:{datetime.now(timezone.utc).date()}",
                               summary=fingerprint.summary(changes), observed_at=datetime.now(timezone.utc), evidence_url=src_url,
                               data={"changes": changes})
        if job.payload.get("watch"):
            conn.execute("UPDATE businesses SET watch_checked_at = now() WHERE id = %s", (biz["id"],))

        sets = {"enrich_status": _STATUS.get(result.status, "failed"), "enrich_note": result.status}
        if site_audit is not None:
            sets.update(tech=json.dumps(tech_found), site_audit=json.dumps(site_audit))
        prov = dict(biz["provenance"] or {})
        best = _best_email(ex.emails, biz["domain"] or normalize.domain(biz["website"]))
        if best and not biz["email"]:
            sets["email"] = best
            prov["email"] = {"source": "website", "at": datetime.now(timezone.utc).isoformat(), "url": src_url}
        if not biz["phone_e164"] and ex.phones:
            sets["phone_e164"] = sorted(ex.phones)[0]
            prov["phone_e164"] = {"source": "website", "at": datetime.now(timezone.utc).isoformat(), "url": src_url}
        sets["provenance"] = json.dumps(prov)
        assignments = ", ".join(f"{k} = %({k})s" for k in sets)
        conn.execute(f"UPDATE businesses SET {assignments}, updated_at = now() WHERE id = %(id)s", {**sets, "id": biz["id"]})
        if hiring_found is not None:  # only a successful check may also clear hiring evidence that is gone
            signals.replace_hiring(conn, ws, biz["id"], hiring_found)
        if site_domain:
            signals.from_domain(conn, ws, biz["id"], site_domain)  # answered from the cache warmed above
        if result.status == "ok":
            signals.replace_site_reviews(conn, ws, biz["id"], reviews.from_jsonld(ex.jsonld, src_url))
        rescore(conn, biz["id"], p)
        queue_verify(conn, ws, search_id, biz["id"], "site", linked=linked)
