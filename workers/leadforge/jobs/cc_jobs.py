"""Common Crawl discovery jobs (Phase 4 Task 6).

cc.area  - one per search: country TLD → candidate domains from the index → one cc.site job each.
cc.site  - crawl one candidate (robots-aware, polite) and add it only when the site places the business in
           the searched area (verify.in_area). Domains a workspace already has are not crawled again here.
"""

from __future__ import annotations

import threading

from leadforge import profiles
from leadforge.common.models import SourceRecord
from leadforge.connectors.cc import index, verify
from leadforge.enrich.crawl import crawl_site
from leadforge.jobs.common import after_upsert
from leadforge.jobs.orchestrate import enqueue
from leadforge.resolve.merge import upsert_business
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load

MAX_CANDIDATES = 30
PRIORITY_CC_SITE = 120  # after Google cells (100+), before website checks (150)
ATTRIBUTION = "Common Crawl index (CC terms of use) + LeadForge crawl"


def _note(conn, search_id: int, text: str | None) -> None:
    conn.execute(
        """UPDATE searches SET progress = CASE WHEN %(t)s::text IS NULL THEN progress - 'cc_note'
                  ELSE progress || jsonb_build_object('cc_note', %(t)s::text) END WHERE id = %(id)s""",
        {"t": text, "id": search_id},
    )


def _with_keepalive(ctx: Ctx, fn):
    """Run a long remote DuckDB read in a thread while keeping the job lease alive."""
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except Exception as exc:  # noqa: BLE001 - re-raised in the job thread
            box["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    while t.is_alive():
        t.join(20)
        if t.is_alive():
            ctx.heartbeat()
    if "error" in box:
        raise box["error"]
    return box["value"]


@handler("cc.area")
def cc_area(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    prefix = index.tld_prefix(p.get("country"))
    if not prefix:
        _note(conn, search["id"], f"Common Crawl finds sites on country domains (.pk, .ae, .co.uk…); not used for {p.get('country')}")
        return
    crawl = index.latest_crawl()
    ranges = _with_keepalive(ctx, lambda: index.load_ranges(crawl))
    files, est = index.plan(ranges, prefix)
    if est > index.MAX_BYTES:
        _note(conn, search["id"], f"Common Crawl skipped: this country's index part is ~{est / 1e9:.1f} GB to read")
        return
    found = _with_keepalive(ctx, lambda: index.candidates(files, prefix, profiles.all_terms(p), MAX_CANDIDATES))
    for c in found:
        enqueue(conn, job.workspace_id, search["id"], "cc.site", {"search_id": search["id"], "domain": c["domain"]},
                PRIORITY_CC_SITE, key=f"cc:{search['id']}:{c['domain']}")
    _note(conn, search["id"], f"Common Crawl ({crawl}): {len(found)} candidate websites to check")


@handler("cc.site")
def cc_site(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    domain = str(job.payload["domain"]).lower()
    if conn.execute("""SELECT 1 FROM businesses b JOIN search_business sb ON sb.business_id = b.id AND sb.search_id = %s
                        WHERE b.workspace_id = %s AND b.domain = %s""", (search["id"], job.workspace_id, domain)).fetchone():
        return  # already a lead of this search (a map source found it): no second crawl
    # A lead from another search (maybe another city) is crawled and checked again; upsert links it if it fits.
    result = crawl_site(f"https://{domain}/", p["country"])
    ctx.heartbeat()
    if result.status != "ok":
        return
    place = verify.in_area(result, p)
    if not place:
        return
    ex = result.extracted
    rec = SourceRecord(source="commoncrawl", source_id=domain, name=place["name"], categories=[],
                       address=place["address"], lat=place["lat"], lng=place["lng"], phone_raw=place["phone"],
                       website=result.final_url, email=sorted(ex.emails)[0] if ex.emails else None,
                       extra={"attribution": ATTRIBUTION, "area_evidence": place["reason"]})
    business_id, _ = upsert_business(conn, job.workspace_id, search["id"], rec, p["country"])
    if business_id is not None:
        after_upsert(conn, job.workspace_id, search, business_id)
