"""registry.lookup - tie one lead to its public company registry entry (Phase 4 Task 7).

Queued after a lead is merged when the search country has a configured registry (UK: Companies House
with the user's free key). The answer, including "no match", is kept for REFRESH_DAYS so repeat searches
do not ask again. A recently incorporated company becomes a `new_company` buying signal."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone

from leadforge import signals
from leadforge.connectors import registry
from leadforge.jobs.orchestrate import enqueue
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Deferred, Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load, rescore

log = logging.getLogger(__name__)

PRIORITY_REGISTRY = 165  # after website checks and email verification
REFRESH_DAYS = 90
RATE_LIMIT_WAIT = 300   # the limit window is 5 minutes


def queue_lookup(conn, workspace_id: int, search: dict, business_id: int) -> None:
    if registry.for_country(search["params"].get("country")) is None:
        return
    # One job per lead per month at most; the handler skips leads answered within REFRESH_DAYS.
    enqueue(conn, workspace_id, search["id"], "registry.lookup", {"search_id": search["id"], "business_id": business_id},
            PRIORITY_REGISTRY, key=f"registry:{business_id}:{date.today():%Y-%m}")


def _note(conn, search_id: int, text: str) -> None:
    conn.execute("UPDATE searches SET progress = progress || jsonb_build_object('registry_note', %s::text) WHERE id = %s",
                 (text, search_id))


@handler("registry.lookup")
def registry_lookup(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
    p = search["params"]
    reg = registry.for_country(p.get("country"))
    if reg is None:
        return
    biz = conn.execute("SELECT id, name, address FROM businesses WHERE id = %s AND workspace_id = %s",
                       (job.payload["business_id"], job.workspace_id)).fetchone()
    if biz is None:
        return  # merged away or deleted since
    if conn.execute("""SELECT 1 FROM business_registrations WHERE business_id = %s AND outcome <> 'error'
                         AND fetched_at > now() - make_interval(days => %s)""", (biz["id"], REFRESH_DAYS)).fetchone():
        return
    try:
        found = reg.lookup(biz, p)
    except registry.RateLimited as exc:
        raise Deferred(RATE_LIMIT_WAIT, "companies_house_rate_limit") from exc
    except registry.KeyRejected:
        log.warning("companies house refused the configured key")
        _note(conn, search["id"], "Companies House refused the API key: check COMPANIES_HOUSE_API_KEY in .env")
        return

    conn.execute(
        """INSERT INTO business_registrations (workspace_id, business_id, registry, outcome, company_number, legal_name,
                   company_status, company_type, incorporated_on, ceased_on, sic_codes, registered_address, match_reason, source_url,
                   fetched_at, created_at, updated_at)
           VALUES (%(ws)s, %(bid)s, %(reg)s, %(outcome)s, %(number)s, %(legal)s, %(status)s, %(type)s, %(inc)s, %(ceased)s, %(sic)s::jsonb,
                   %(addr)s, %(reason)s, %(url)s, now(), now(), now())
           ON CONFLICT (business_id) DO UPDATE SET registry = EXCLUDED.registry, outcome = EXCLUDED.outcome,
               company_number = EXCLUDED.company_number, legal_name = EXCLUDED.legal_name,
               company_status = EXCLUDED.company_status, company_type = EXCLUDED.company_type,
               incorporated_on = EXCLUDED.incorporated_on, ceased_on = EXCLUDED.ceased_on, sic_codes = EXCLUDED.sic_codes,
               registered_address = EXCLUDED.registered_address, match_reason = EXCLUDED.match_reason,
               source_url = EXCLUDED.source_url, fetched_at = now(), updated_at = now()""",
        {"ws": job.workspace_id, "bid": biz["id"], "reg": reg.name, "outcome": found.outcome, "number": found.company_number,
         "legal": found.legal_name, "status": found.company_status, "type": found.company_type, "inc": found.incorporated_on, "ceased": found.ceased_on,
         "sic": json.dumps(found.sic_codes), "addr": found.registered_address, "reason": found.match_reason,
         "url": found.source_url},
    )
    if found.outcome == "matched" and found.incorporated_on:
        if signals.from_registration(conn, job.workspace_id, biz["id"], found, datetime.now(timezone.utc)):
            rescore(conn, biz["id"], p)
    elif found.outcome == "dissolved":
        ceased = _date(found.ceased_on)
        signals.record(conn, job.workspace_id, biz["id"], "closed", "companies_house", key=str(found.company_number),
                       summary=f"{found.legal_name or 'The company'} at this postcode was dissolved"
                               + (f" on {ceased.day} {ceased:%B %Y}" if ceased else "") + ": the listing may be out of date",
                       observed_at=ceased, evidence_url=found.source_url, data={"company_status": found.company_status})


def _date(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=timezone.utc) if value else None
    except ValueError:
        return None
