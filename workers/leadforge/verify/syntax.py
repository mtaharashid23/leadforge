"""Stage 1: syntax (practical RFC 5321/5322 subset with IDNA) via email-validator, no network."""

from __future__ import annotations

from email_validator import EmailNotValidError, validate_email


def check(email: str) -> tuple[str | None, str | None]:
    """Return (normalized lower-case address, None) or (None, reason)."""
    try:
        v = validate_email((email or "").strip(), check_deliverability=False, allow_smtputf8=True)
    except EmailNotValidError as exc:
        return None, str(exc)[:200]
    return v.normalized.lower(), None
