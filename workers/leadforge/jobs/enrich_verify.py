"""enrich.verify: verify a lead's email contacts and phone, pick the best email, rescore (spec §7 stage 7, §8)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from leadforge.resolve import normalize
from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler
from leadforge.runner.searches import load, rescore
from leadforge.verify import dns, smtp, syntax
from leadforge.verify.verdict import RANK, decide

_resolver: dns.Resolver | None = None


def get_resolver() -> dns.Resolver:
    global _resolver
    if _resolver is None:
        _resolver = dns.DnsPythonResolver()
    return _resolver


def _mode() -> str:
    return "smtp" if os.environ.get("VERIFIER_MODE", "dns").lower() == "smtp" else "dns"


def _verify_email(conn, value: str, origin: str, business_domain: str | None):
    norm, reason = syntax.check(value)
    profile = None
    if norm:
        try:
            profile = dns.cached_profile(conn, norm.rsplit("@", 1)[1], get_resolver())
        except dns.LookupFailed:
            profile = None
    probe = None
    if _mode() == "smtp" and profile is not None and profile.status == "ok":
        probe = smtp.probe(norm, profile, helo_host=os.environ.get("SMTP_HELO", "localhost"),
                           mail_from=os.environ.get("SMTP_MAIL_FROM", "verify@localhost"))
    return decide(norm or value, syntax_reason=reason, profile=profile, origin=origin,
                  business_domain=business_domain, smtp=probe)


@handler("enrich.verify")
def enrich_verify(ctx: Ctx, job: Job) -> None:
    conn = ctx.conn
    search = load(conn, job.search_id or int(job.payload["search_id"]), job.workspace_id)  # unlinked after a watch re-check
    p = search["params"]
    biz = conn.execute("SELECT * FROM businesses WHERE id = %s AND workspace_id = %s",
                       (job.payload["business_id"], job.workspace_id)).fetchone()
    if biz is None or biz["status"] == "suppressed":
        return
    business_domain = biz["domain"] or normalize.domain(biz["website"])

    # Network lookups first, outside any transaction (DNS can take seconds).
    results = []
    for c in conn.execute("SELECT id, value, origin FROM business_contacts WHERE business_id = %s AND kind = 'email' ORDER BY id",
                          (biz["id"],)).fetchall():
        results.append((c, _verify_email(conn, c["value"], c["origin"], business_domain)))
        ctx.heartbeat()

    with conn.transaction():
        for c, v in results:
            conn.execute(
                """UPDATE business_contacts SET verdict = %s, confidence = %s, verify_detail = %s, verified_at = now()
                    WHERE id = %s""",
                (v.verdict, v.confidence, json.dumps({**v.detail, "mode": _mode()}), c["id"]),
            )
        sets: dict = {}
        # Show the most deliverable email: verdict first, own domain next, then the one already shown.
        ranked = sorted(results, key=lambda cv: (-RANK.get(cv[1].verdict, 0), cv[1].detail.get("origin") == "guessed",
                                                 not (business_domain and cv[0]["value"].endswith("@" + business_domain)),
                                                 cv[0]["value"] != biz["email"]))
        ranked = [cv for cv in ranked if cv[0]["origin"] == "published"]  # guesses stay contacts, never the lead's email
        if ranked:
            top_contact, top = ranked[0]
            sets["email_verdict"] = top.verdict
            if top_contact["value"] != biz["email"] and top.verdict != "invalid":
                prov = dict(biz["provenance"] or {})
                prov["email"] = {"source": "verifier", "at": datetime.now(timezone.utc).isoformat(), "reason": "best verdict"}
                sets.update(email=top_contact["value"], provenance=json.dumps(prov))
            elif top.verdict == "invalid" and biz["email"]:
                sets["email"] = None  # every email bounced at DNS level; keep the contacts, hide from the lead
        if sets:
            assignments = ", ".join(f"{k} = %({k})s" for k in sets)
            conn.execute(f"UPDATE businesses SET {assignments}, updated_at = now() WHERE id = %(id)s", {**sets, "id": biz["id"]})
        rescore(conn, biz["id"], p)
