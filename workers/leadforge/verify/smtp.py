"""Stage 4 (VERIFIER_MODE=smtp only): RCPT probe against the lowest-preference MX (spec §8).

EHLO → MAIL FROM → RCPT TO <address> → RCPT TO <random local part> (catch-all check) → QUIT.
DATA is never sent, so no mail is ever delivered. A block/policy reply stops the probe; we do not
retry from another IP (principle: never evade). Off by default: home ISPs block port 25.
"""

from __future__ import annotations

import secrets
import smtplib
import socket
from dataclasses import dataclass

from leadforge.common.http import is_public_ip

_BLOCK_HINTS = ("spamhaus", "blocked", "blacklist", "blocklist", "denied", "policy", "reputation", "rbl", "banned")


@dataclass
class SmtpResult:
    status: str  # accepted | rejected | greylisted | blocked | error
    code: int | None
    message: str
    catch_all: bool | None = None


def _classify(code: int, msg: str) -> str:
    low = msg.lower()
    if 200 <= code < 300:
        return "accepted"
    if 400 <= code < 500:
        return "greylisted"
    if any(h in low for h in _BLOCK_HINTS) or (code == 554 and "5.7" in low):
        return "blocked"
    if code in (550, 551, 553) or "5.1.1" in low or "5.1.0" in low:
        return "rejected"
    return "error"


def probe(email: str, profile, *, helo_host: str, mail_from: str, timeout: float = 15.0,
          factory=smtplib.SMTP) -> SmtpResult:
    hosts = [h for _, h in profile.mx if h not in ("", ".")] or [profile.domain]
    host = hosts[0]
    try:
        addrs = {i[4][0] for i in socket.getaddrinfo(host, 25)} if factory is smtplib.SMTP else {"0.0.0.0"}
    except socket.gaierror:
        return SmtpResult("error", None, "mx unresolvable")
    if factory is smtplib.SMTP and not all(is_public_ip(a) for a in addrs):
        return SmtpResult("error", None, "mx not public")
    try:
        s = factory(host, 25, timeout=timeout, local_hostname=helo_host)
    except (OSError, smtplib.SMTPException) as exc:
        return SmtpResult("error", None, f"connect: {type(exc).__name__}")
    try:
        code, msg = s.ehlo()
        if code >= 400:
            return SmtpResult(_classify(code, _txt(msg)), code, _txt(msg))
        code, msg = s.mail(mail_from)
        if code >= 400:
            return SmtpResult(_classify(code, _txt(msg)), code, _txt(msg))
        code, msg = s.rcpt(email)
        status = _classify(code, _txt(msg))
        result = SmtpResult(status, code, _txt(msg))
        if status == "accepted":
            fake = f"lf-{secrets.token_hex(6)}@{email.split('@')[1]}"
            c2, m2 = s.rcpt(fake)
            result.catch_all = _classify(c2, _txt(m2)) == "accepted"
        return result
    except (OSError, smtplib.SMTPException) as exc:
        return SmtpResult("error", None, f"smtp: {type(exc).__name__}")
    finally:
        try:
            s.quit()
        except Exception:  # noqa: BLE001 - closing a dead session is best effort
            pass


def _txt(msg) -> str:
    return (msg.decode("utf-8", "replace") if isinstance(msg, bytes) else str(msg))[:300]
