"""Test doubles shared across test packages."""

from __future__ import annotations

from leadforge.verify import dns


class FakeResolver:
    """mx: domain -> list[(pref, host)] | "nx" | "fail"; addrs: host -> list[ip] | "fail"."""

    def __init__(self, mx: dict, addrs: dict | None = None):
        self._mx, self._addrs = mx, addrs or {}

    def mx(self, domain: str):
        v = self._mx.get(domain, "nx")
        if v == "nx":
            raise dns.NoDomain(domain)
        if v == "fail":
            raise dns.LookupFailed(domain)
        return v

    def addresses(self, host: str):
        v = self._addrs.get(host, [])
        if v == "fail":
            raise dns.LookupFailed(host)
        return v
