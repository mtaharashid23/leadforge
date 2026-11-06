"""Website audit (spec §7 stage 5b): cheap, honest checks on the homepage we already fetched, plus
one TLS handshake for certificate validity/expiry. Issues feed the score's "need" dimension."""

from __future__ import annotations

import re
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from leadforge.common.http import is_public_ip

SLOW_TTFB_MS = 1500
HEAVY_PAGE_BYTES = 3 * 1024 * 1024
SSL_EXPIRING_DAYS = 30
TLS_TIMEOUT = 6.0

_ANALYTICS = {"analytics", "ads"}
_YEAR = re.compile(r"(?:©|&copy;|\(c\)|copyright)[^<]{0,40}?((?:19|20)\d{2})(?:\s*[-–—]\s*((?:19|20)\d{2}))?", re.I)


@dataclass
class TlsInfo:
    valid: bool
    days_left: int | None
    error: str | None


def tls_info(host: str, port: int = 443, timeout: float = TLS_TIMEOUT) -> TlsInfo | None:
    """Verify the certificate the way a browser would, connecting only to a public IP. None = no answer."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return None
    addrs = [i[4][0] for i in infos if is_public_ip(i[4][0])]
    if not addrs:
        return None
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((addrs[0], port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
    except ssl.SSLCertVerificationError as exc:
        return TlsInfo(False, None, (exc.verify_message or str(exc))[:120])
    except (OSError, ssl.SSLError):
        return None
    not_after = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc)
    return TlsInfo(True, (not_after - datetime.now(timezone.utc)).days, None)


def _copyright_year(html: str) -> int | None:
    years = [int(y) for m in _YEAR.finditer(html) for y in m.groups() if y]
    return max(years) if years else None


def audit(html: str, *, final_url: str, ttfb_ms: int | None, page_bytes: int, tls: TlsInfo | None,
          tech_found: list[dict], year: int | None = None) -> dict:
    year = year or datetime.now(timezone.utc).year
    head = html[:200_000]
    https = urlsplit(final_url).scheme == "https"
    viewport = re.search(r"<meta[^>]+name\s*=\s*['\"]?viewport", head, re.I) is not None
    title_m = re.search(r"<title[^>]*>([^<]{1,200})</title>", head, re.I)
    desc = re.search(r"<meta[^>]+name\s*=\s*['\"]?description", head, re.I) is not None
    cy = _copyright_year(html)

    issues: list[str] = []
    if not https:
        issues.append("no_https")
    elif tls is not None and not tls.valid:
        issues.append("ssl_invalid")
    elif tls is not None and tls.days_left is not None and tls.days_left < SSL_EXPIRING_DAYS:
        issues.append("ssl_expiring")
    if not viewport:
        issues.append("no_viewport")
    if cy is not None and cy < year - 1:
        issues.append("stale_copyright")
    if (ttfb_ms is not None and ttfb_ms > SLOW_TTFB_MS) or page_bytes > HEAVY_PAGE_BYTES:
        issues.append("slow")
    if not title_m:
        issues.append("no_title")
    if not desc:
        issues.append("no_meta_description")
    if not any(t["category"] in _ANALYTICS for t in tech_found):
        issues.append("no_analytics")

    return {
        "https": https, "ssl_valid": None if tls is None else tls.valid, "ssl_days_left": None if tls is None else tls.days_left,
        "ssl_error": None if tls is None else tls.error, "viewport": viewport, "title": title_m.group(1).strip() if title_m else None,
        "meta_description": desc, "copyright_year": cy, "ttfb_ms": ttfb_ms, "page_kb": round(page_bytes / 1024),
        "issues": issues, "checked_at": datetime.now(timezone.utc).isoformat(),
    }
