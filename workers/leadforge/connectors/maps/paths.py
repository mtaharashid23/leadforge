"""Declarative index-path registry for one place array `p = d[64][i][1]` (spec §5.2).

Observed 2026-11 (docs/research/05). Paths are tried in order; the parser keeps the first value
that passes the field's validator. When Google moves a slot, add the new path in front and keep
the old one as a fallback. Bump `parser.PARSER_VERSION` whenever this file changes meaning.
"""

from __future__ import annotations

Path = tuple[int, ...]

# Top-level response slots.
RESULTS_PATH: Path = (64,)        # d[64] = list of result entries
PLACE_IN_ENTRY: Path = (1,)       # e[1] = organic place array (None for ad-only entries)

FIELD_PATHS: dict[str, list[Path]] = {
    "name": [(11,)],
    # [39] is address-only; [18] is "name, address" (prefix stripped by the parser).
    "address": [(39,), (18,)],
    # [178][0][1] = [[national, 1], [international, 2]]; [178][0][0] = display; [178][0][3] = digits.
    # The parser prefers the first candidate starting with "+".
    "phone": [(178, 0, 1, 1, 0), (178, 0, 1, 0, 0), (178, 0, 0), (178, 0, 3)],
    "phone_display": [(178, 0, 0)],
    "website": [(7, 0)],
    "rating": [(4, 7)],
    # [4][8] was observed in an earlier run; [4][3][1] is the "1,341 reviews" text.
    "review_count": [(4, 8), (4, 3, 1)],
    "categories": [(13,)],
    "coords": [(9,)],             # [None, None, lat, lng]
    "data_id": [(10,), (227, 0, 0)],
    "place_id": [(78,), (227, 0, 4)],
    "kg_mid": [(89,), (227, 0, 3)],
    "hours": [(203, 0), (34, 1)],
    "plus_code": [(183, 2, 2, 0)],
    "timezone": [(30,)],
    "type": [(88, 1)],
}

# Fields that may be recovered by a recursive scan of the place array when every path fails.
# Only shapes that cannot be mistaken for another field are scanned (never phone/website/etc.).
SCANNABLE_FIELDS = ("data_id", "place_id")
