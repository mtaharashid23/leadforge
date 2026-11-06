"""Combine verifier stages into one verdict (spec §8, Phase 2 rulings).

`confidence` is our estimate that mail to the address is delivered (None = we do not know).
DNS mode never says `valid`: without an SMTP probe the best is `likely_valid`.
`unknown` is never turned into `invalid`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from leadforge.verify import lists

GIANTS_ACCEPT_ALL = frozenset({"microsoft", "yahoo"})  # accept RCPT for unknown users → soft verdict


@dataclass
class Verdict:
    verdict: str
    confidence: float | None
    detail: dict = field(default_factory=dict)


def decide(email: str, *, syntax_reason: str | None, profile, origin: str, business_domain: str | None,
           smtp=None) -> Verdict:
    local, _, domain = email.rpartition("@")
    detail: dict = {"origin": origin, "role": lists.is_role(local) if local else False,
                    "free": lists.is_free(domain) if domain else False}
    if syntax_reason:
        return Verdict("invalid", 0.01, {**detail, "reason": "syntax", "syntax": syntax_reason})
    if profile is None:
        return Verdict("unknown", None, {**detail, "reason": "dns_failed"})
    detail.update({"mx": [h for _, h in profile.mx][:3], "provider": profile.provider})
    if profile.status == "no_domain":
        return Verdict("invalid", 0.02, {**detail, "reason": "nxdomain"})
    if profile.status == "no_mail":
        return Verdict("invalid", 0.03, {**detail, "reason": getattr(profile, "reason", None) or "no_mail"})
    if lists.is_disposable(domain):
        return Verdict("risky", 0.3, {**detail, "reason": "disposable"})

    if smtp is not None:
        detail["smtp"] = smtp.status
        detail["smtp_code"] = smtp.code
        if smtp.status == "rejected":
            return Verdict("invalid", 0.05, {**detail, "reason": "smtp_rejected"})
        if smtp.status == "accepted":
            detail["catch_all"] = bool(smtp.catch_all)
            if smtp.catch_all:
                return Verdict("risky", 0.5, {**detail, "reason": "catch_all"})
            if profile.provider in GIANTS_ACCEPT_ALL:
                return Verdict("valid_soft", 0.7, {**detail, "reason": "provider_accepts_all"})
            return Verdict("valid", 0.93, {**detail, "reason": "smtp_accepted"})
        # greylisted / blocked / error → we learned nothing; fall through to the DNS verdict

    if origin == "guessed":
        return Verdict("risky", 0.35, {**detail, "reason": "guessed_unverified"})
    own = bool(business_domain) and (domain == business_domain or domain.endswith("." + business_domain))
    if own:
        return Verdict("likely_valid", 0.8, {**detail, "reason": "published_own_domain"})
    if detail["free"]:
        return Verdict("likely_valid", 0.72, {**detail, "reason": "published_free_provider"})
    return Verdict("likely_valid", 0.65, {**detail, "reason": "published_other_domain"})


RANK = {"valid": 6, "valid_soft": 5, "likely_valid": 4, "risky": 3, "unknown": 2, "invalid": 1}


def best(verdicts: list[str]) -> str | None:
    return max(verdicts, key=lambda v: RANK.get(v, 0)) if verdicts else None
