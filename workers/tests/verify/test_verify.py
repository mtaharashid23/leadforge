"""Email + phone verifier (spec §8, Phase 2 plan Task 2). DNS answers come from a fake resolver."""

from __future__ import annotations

import pytest

from fakes import FakeResolver
from leadforge.verify import dns, lists, phone, smtp, syntax
from leadforge.verify.verdict import decide


GOOD = FakeResolver(
    {"acme.pk": [(10, "aspmx.l.google.com"), (20, "alt1.aspmx.l.google.com")],
     "gmail.com": [(5, "gmail-smtp-in.l.google.com")],
     "nullmx.com": [(0, ".")],
     "inside.pk": [(10, "mail.inside.pk")],
     "anoffice.pk": [],
     "mailinator.com": [(10, "mail.mailinator.com")],
     "slow.pk": "fail"},
    {"aspmx.l.google.com": ["142.250.4.27"], "alt1.aspmx.l.google.com": ["142.250.4.28"],
     "gmail-smtp-in.l.google.com": ["142.250.4.26"], "mail.inside.pk": ["10.0.0.5"],
     "anoffice.pk": ["203.0.113.80", "8.8.4.4"], "mail.mailinator.com": ["3.212.10.10"]},
)


def verdict_for(email: str, origin: str = "published", business_domain: str | None = None, resolver=GOOD, probe=None):
    norm, reason = syntax.check(email)
    prof = None
    if norm:
        try:
            prof = dns.profile(norm.split("@")[1], resolver)
        except dns.LookupFailed:
            prof = None
    return decide(norm or email, syntax_reason=reason, profile=prof, origin=origin, business_domain=business_domain, smtp=probe)


# --- syntax + lists ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["plainaddress", "a@b", "two@@acme.pk", "space in@acme.pk", "x@-acme.pk", "info@acme..pk"])
def test_syntax_rejects_malformed(bad):
    norm, reason = syntax.check(bad)
    assert norm is None and reason


def test_syntax_normalises_domain_case():
    assert syntax.check("Info@ACME.PK")[0] == "info@acme.pk"


def test_lists():
    assert lists.is_role("info") and lists.is_role("sales") and not lists.is_role("ahmed.khan")
    assert lists.is_free("gmail.com") and lists.is_free("hotmail.co.uk") and not lists.is_free("acme.pk")
    assert lists.is_disposable("mailinator.com") and not lists.is_disposable("acme.pk")


# --- DNS profile ------------------------------------------------------------------------------

def test_profile_mx_sorted_and_provider():
    p = dns.profile("acme.pk", GOOD)
    assert p.status == "ok" and p.accepts_mail and p.provider == "google"
    assert [h for _, h in p.mx] == ["aspmx.l.google.com", "alt1.aspmx.l.google.com"]


def test_profile_null_mx_is_no_mail():
    p = dns.profile("nullmx.com", GOOD)
    assert p.status == "no_mail" and p.null_mx and not p.accepts_mail


def test_profile_private_only_mx_is_no_mail():
    p = dns.profile("inside.pk", GOOD)
    assert p.status == "no_mail" and p.reason == "mx_private"


def test_profile_a_record_fallback():
    p = dns.profile("anoffice.pk", GOOD)
    assert p.status == "ok" and p.accepts_mail and p.reason == "a_fallback"


def test_profile_nxdomain():
    assert dns.profile("nowhere-xyz.pk", GOOD).status == "no_domain"


def test_profile_lookup_failure_raises():
    with pytest.raises(dns.LookupFailed):
        dns.profile("slow.pk", GOOD)


# --- verdicts (DNS mode) ----------------------------------------------------------------------

def test_published_on_own_domain_is_likely_valid():
    v = verdict_for("info@acme.pk", business_domain="acme.pk")
    assert v.verdict == "likely_valid" and v.confidence >= 0.75 and v.detail["role"] is True


def test_free_provider_published_is_likely_valid_lower():
    v = verdict_for("ahmed.dental@gmail.com", business_domain="acme.pk")
    assert v.verdict == "likely_valid" and v.confidence < verdict_for("info@acme.pk", business_domain="acme.pk").confidence
    assert v.detail["free"] is True


@pytest.mark.parametrize("email", ["bad@@acme.pk", "info@nowhere-xyz.pk", "info@nullmx.com", "info@inside.pk"])
def test_invalid_cases(email):
    assert verdict_for(email).verdict == "invalid"


def test_disposable_is_risky():
    assert verdict_for("x@mailinator.com").verdict == "risky"


def test_guessed_role_is_risky_not_valid():
    v = verdict_for("contact@acme.pk", origin="guessed", business_domain="acme.pk")
    assert v.verdict == "risky" and v.detail["origin"] == "guessed"


def test_dns_failure_is_unknown_never_invalid():
    v = verdict_for("info@slow.pk")
    assert v.verdict == "unknown" and v.confidence is None


def test_dns_mode_never_says_valid():
    for e in ["info@acme.pk", "a@gmail.com", "x@anoffice.pk"]:
        assert verdict_for(e, business_domain="acme.pk").verdict != "valid"


# --- SMTP results (only used when VERIFIER_MODE=smtp) -----------------------------------------

def test_smtp_rejected_is_invalid():
    v = verdict_for("nobody@acme.pk", probe=smtp.SmtpResult("rejected", 550, "5.1.1 user unknown", catch_all=False))
    assert v.verdict == "invalid"


def test_smtp_accepted_catch_all_is_risky():
    v = verdict_for("info@anoffice.pk", probe=smtp.SmtpResult("accepted", 250, "ok", catch_all=True))
    assert v.verdict == "risky" and v.detail["catch_all"] is True


def test_smtp_accepted_on_own_server_is_valid():
    v = verdict_for("info@anoffice.pk", probe=smtp.SmtpResult("accepted", 250, "ok", catch_all=False))
    assert v.verdict == "valid" and v.confidence >= 0.9


def test_smtp_greylisted_falls_back_to_dns_verdict():
    v = verdict_for("info@acme.pk", business_domain="acme.pk", probe=smtp.SmtpResult("greylisted", 451, "try later", catch_all=None))
    assert v.verdict == "likely_valid" and v.detail["smtp"] == "greylisted"


def test_smtp_probe_never_sends_data():
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout, local_hostname):
            calls.append(("connect", host))

        def ehlo(self):
            calls.append(("ehlo",))
            return 250, b"ok"

        def mail(self, sender):
            calls.append(("mail", sender))
            return 250, b"ok"

        def rcpt(self, rcpt):
            calls.append(("rcpt", rcpt))
            return (250, b"ok") if rcpt == "info@anoffice.pk" else (550, b"5.1.1 no such user")

        def quit(self):
            calls.append(("quit",))

        def data(self, *_):  # pragma: no cover - must never be called
            raise AssertionError("DATA must never be sent")

    prof = dns.profile("anoffice.pk", GOOD)
    res = smtp.probe("info@anoffice.pk", prof, helo_host="verify.example.org", mail_from="probe@example.org", factory=FakeSMTP)
    assert res.status == "accepted" and res.catch_all is False
    assert [c[0] for c in calls] == ["connect", "ehlo", "mail", "rcpt", "rcpt", "quit"]


# --- phone ------------------------------------------------------------------------------------

def test_phone_verdicts():
    assert phone.verdict("+923001234567", {"google_maps", "osm"}, whatsapp_published=False) == "verified"
    assert phone.verdict("+923001234567", {"google_maps"}, whatsapp_published=True) == "verified"
    assert phone.verdict("+923001234567", {"google_maps"}, whatsapp_published=False) == "plausible"
    assert phone.verdict("+92329216", {"google_maps", "osm"}, whatsapp_published=False) == "invalid"
    assert phone.verdict(None, set(), whatsapp_published=False) is None
