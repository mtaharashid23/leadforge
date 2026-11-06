"""Words that never say which trade a business is in, shared by keyword matching (Foursquare) and the
fit score. "promotional products" must not match a cosmetics shop called "... Products", "ac repair" must
not match every car workshop, "pest control" must not match "Pesto". Whole phrases still match."""

from __future__ import annotations

import re

FILLER = frozenset("""
    a an and the of for & at by in on near best top new old general international
    co company ltd pvt private limited group enterprises traders trading house
    shop shops store stores centre center office clinic services service solutions agency point
    products product supplier suppliers supply supplies order orders maker makers works work
    repair repairs control care
    custom team quality professional online express digital smart premium local home
""".split())

_ASCII_WORD = re.compile(r"^[a-z0-9][a-z0-9 &'-]*$")


def is_ascii_term(term: str) -> bool:
    return bool(_ASCII_WORD.match(term))


def word_pattern(term: str) -> str:
    """Regex (RE2/Python compatible) that finds `term` as whole word(s), singular or plural."""
    stem = term[:-1] if len(term) > 3 and term.endswith("s") and not term.endswith("ss") else term
    return r"\b" + re.escape(stem) + r"(s|es)?\b"
