"""enrich.site: crawl a business website for contacts, then rescore (spec §7 stages 3–4)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from leadforge.enrich.crawl import crawl_site
from leadforge.resolve import normalize
from leadforge.resolve.merge import add_contact, is_suppressed
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load, rescore

_STATUS = {"ok": "done", "robots_disallowed": "skipped", "not_html": "skipped", "unreachable": "failed", "blocked": "failed"}


def _best_email(emails: set[str], domain: str | None) -> str | None:
    if not emails:
        return None
    ranked = sorted(emails, key=lambda e: (0 if domain and e.endswith("@" + domain) else 1,
                                           0 if e.split("@")[0] in ("info", "contact", "hello", "sales", "office") else 1, e))
    return ranked[0]


@handler("enrich.site")
def enrich_site(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id, job.workspace_id)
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
    ex = result.extracted
    src_url = result.final_url or biz["website"]
    ws = job.workspace_id
    ex.emails = {e for e in ex.emails if not is_suppressed(conn, ws, [("email", e)])}
    ex.phones = {n for n in ex.phones if not is_suppressed(conn, ws, [("phone", n)])}
    ex.whatsapp = {n for n in ex.whatsapp if not is_suppressed(conn, ws, [("phone", n)])}

    with conn.transaction():
        for email in sorted(ex.emails):
            add_contact(conn, biz["id"], "email", email, "website", source_url=src_url)
        for phone in sorted(ex.phones):
            add_contact(conn, biz["id"], "phone", phone, "website", source_url=src_url)
        for wa in sorted(ex.whatsapp):
            add_contact(conn, biz["id"], "whatsapp", wa, "website", source_url=src_url)
        for network, url in sorted(ex.socials.items()):
            add_contact(conn, biz["id"], "social", url, "website", label=network, source_url=src_url)

        sets = {"enrich_status": _STATUS.get(result.status, "failed"), "enrich_note": result.status}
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
        rescore(conn, biz["id"], p["keywords"])
