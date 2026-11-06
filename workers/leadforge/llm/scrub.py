"""Strip personal data before text goes to a free cloud model (spec §27: some free tiers train on prompts).

Only public business text should leave the machine: emails, phone numbers and URLs with query strings are
replaced by placeholders. Business names stay (they are the point of the task); people's names are not
sent because callers never include contact persons.
"""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)")
_URL_QUERY = re.compile(r"(https?://[^\s?#]+)[?#][^\s]*")


def scrub(text: str) -> str:
    text = _EMAIL.sub("[email]", text or "")
    text = _URL_QUERY.sub(r"\1", text)
    return _PHONE.sub("[phone]", text)
