"""Shared outbound-HTTP rules: identifiable User-Agent, SSRF guard, block signal."""

from __future__ import annotations

import ipaddress
import socket

USER_AGENT = "LeadForge/0.1 (+self-hosted lead research)"


class Blocked(Exception):
    """The remote side refused us (rate limit, challenge, ban). Back off; never evade."""


def is_public_ip(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified or not ip.is_global)


def is_public_host(host: str) -> bool:
    """True only if every address the host resolves to is a public unicast IP."""
    if not host:
        return False
    host = host.strip("[]")
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return False
    addrs = {info[4][0] for info in infos}
    if not addrs:
        return False
    return all(is_public_ip(addr) for addr in addrs)
