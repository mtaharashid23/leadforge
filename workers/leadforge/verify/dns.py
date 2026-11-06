"""Stage 3: DNS profile of a mail domain (spec §8): MX → A/AAAA fallback, null MX (RFC 7505),
MX hosts that only resolve to private IPs, and the hosting provider. Cached per domain in
`domain_email_profiles` (public DNS facts, shared); lookup failures are never cached."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

from leadforge.common.http import is_public_ip

CACHE_DAYS = 7

# MX host suffix → provider. Giants matter for verdicts (accept-all behaviour, §21).
_PROVIDERS = [
    ("google.com", "google"), ("googlemail.com", "google"),
    ("mail.protection.outlook.com", "microsoft"), ("outlook.com", "microsoft"), ("hotmail.com", "microsoft"),
    ("yahoodns.net", "yahoo"), ("yahoo.com", "yahoo"),
    ("zoho.com", "zoho"), ("zoho.eu", "zoho"), ("zoho.in", "zoho"), ("zohomail.com", "zoho"),
    ("protonmail.ch", "proton"), ("icloud.com", "apple"),
    ("secureserver.net", "godaddy"), ("titan.email", "titan"), ("privateemail.com", "namecheap"),
    ("registrar-servers.com", "namecheap"), ("hostinger.com", "hostinger"), ("mimecast.com", "mimecast"),
    ("pphosted.com", "proofpoint"), ("yandex.net", "yandex"), ("yandex.ru", "yandex"),
]


class NoDomain(Exception):
    """NXDOMAIN: the domain does not exist."""


class LookupFailed(Exception):
    """Timeout / SERVFAIL / no nameservers: we do not know. Never turned into 'invalid'."""


class Resolver(Protocol):
    def mx(self, domain: str) -> list[tuple[int, str]]: ...  # [] = domain exists, no MX
    def addresses(self, host: str) -> list[str]: ...  # [] = host has no A/AAAA


@dataclass
class DomainProfile:
    domain: str
    status: str  # ok | no_domain | no_mail
    mx: list[tuple[int, str]] = field(default_factory=list)
    null_mx: bool = False
    accepts_mail: bool = False
    provider: str | None = None
    reason: str | None = None
    catch_all: bool | None = None


def provider_for(hosts: list[str]) -> str | None:
    for host in hosts:
        h = host.lower().rstrip(".")
        for suffix, name in _PROVIDERS:
            if h == suffix or h.endswith("." + suffix):
                return name
    return "other" if hosts else None


def profile(domain: str, resolver: Resolver) -> DomainProfile:
    domain = domain.lower().rstrip(".")
    try:
        mx = sorted(((int(p), h.lower().rstrip(".")) for p, h in resolver.mx(domain)), key=lambda x: (x[0], x[1]))
    except NoDomain:
        return DomainProfile(domain, "no_domain", reason="nxdomain")

    if len(mx) == 1 and mx[0][1] in ("", "."):
        return DomainProfile(domain, "no_mail", mx=[(0, ".")], null_mx=True, reason="null_mx")

    if not mx:  # RFC 5321 §5.1: no MX → the domain's own A/AAAA is the implicit MX
        addrs = resolver.addresses(domain)
        public = [a for a in addrs if is_public_ip(a)]
        if public:
            return DomainProfile(domain, "ok", accepts_mail=True, provider="other", reason="a_fallback")
        return DomainProfile(domain, "no_mail", reason="no_mx_no_a" if not addrs else "a_private")

    hosts = [h for _, h in mx if h not in ("", ".")]
    any_public = False
    any_resolved = False
    for host in hosts:
        addrs = resolver.addresses(host)
        any_resolved = any_resolved or bool(addrs)
        if any(is_public_ip(a) for a in addrs):
            any_public = True
            break
    if not any_public:
        return DomainProfile(domain, "no_mail", mx=mx, provider=provider_for(hosts),
                             reason="mx_private" if any_resolved else "mx_unresolvable")
    return DomainProfile(domain, "ok", mx=mx, accepts_mail=True, provider=provider_for(hosts))


DEFAULT_SERVERS = "1.1.1.1,8.8.8.8,9.9.9.9"


class DnsPythonResolver:
    """Real resolver (dnspython), 4 s per server, 10 s overall. Queries the servers in `DNS_SERVERS`
    (default: public resolvers) directly: Docker's embedded DNS times out or SERVFAILs on some
    NXDOMAIN answers, which would turn "no such domain" into "unknown". Set DNS_SERVERS=system to
    use /etc/resolv.conf, or point it at your own Unbound."""

    def __init__(self, timeout: float = 4.0, lifetime: float = 10.0, servers: str | None = None):
        import os

        import dns.resolver

        servers = servers or os.environ.get("DNS_SERVERS", DEFAULT_SERVERS)
        if servers.strip().lower() == "system":
            self._r = dns.resolver.Resolver()
        else:
            self._r = dns.resolver.Resolver(configure=False)
            self._r.nameservers = [s.strip() for s in servers.split(",") if s.strip()]
        self._r.timeout, self._r.lifetime = timeout, lifetime

    def mx(self, domain: str) -> list[tuple[int, str]]:
        import dns.exception
        import dns.resolver

        try:
            ans = self._r.resolve(domain, "MX")
        except dns.resolver.NXDOMAIN:
            raise NoDomain(domain) from None
        except dns.resolver.NoAnswer:
            return []
        except (dns.exception.Timeout, dns.resolver.NoNameservers, dns.resolver.LifetimeTimeout) as exc:
            raise LookupFailed(f"{domain}: {type(exc).__name__}") from None
        return [(r.preference, r.exchange.to_text()) for r in ans]

    def addresses(self, host: str) -> list[str]:
        import dns.exception
        import dns.resolver

        out: list[str] = []
        for rtype in ("A", "AAAA"):
            try:
                out += [r.to_text() for r in self._r.resolve(host, rtype)]
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                continue
            except (dns.exception.Timeout, dns.resolver.NoNameservers, dns.resolver.LifetimeTimeout) as exc:
                raise LookupFailed(f"{host}: {type(exc).__name__}") from None
        return out


def cached_profile(conn, domain: str, resolver: Resolver) -> DomainProfile:
    """Profile from the shared cache when fresh, else look it up and store it. Raises LookupFailed."""
    domain = domain.lower().rstrip(".")
    row = conn.execute(
        """SELECT * FROM domain_email_profiles WHERE domain = %s AND checked_at > now() - make_interval(days => %s)""",
        (domain, CACHE_DAYS),
    ).fetchone()
    if row:
        return DomainProfile(domain, row["status"], mx=[tuple(m) for m in row["mx"]], null_mx=row["null_mx"],
                             accepts_mail=row["accepts_mail"], provider=row["provider"], catch_all=row["catch_all"])
    p = profile(domain, resolver)
    conn.execute(
        """INSERT INTO domain_email_profiles (domain, status, mx, null_mx, accepts_mail, provider, catch_all, checked_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, now())
           ON CONFLICT (domain) DO UPDATE SET status = EXCLUDED.status, mx = EXCLUDED.mx, null_mx = EXCLUDED.null_mx,
               accepts_mail = EXCLUDED.accepts_mail, provider = EXCLUDED.provider, catch_all = EXCLUDED.catch_all,
               checked_at = now()""",
        (domain, p.status, json.dumps(p.mx), p.null_mx, p.accepts_mail, p.provider, p.catch_all),
    )
    return p
