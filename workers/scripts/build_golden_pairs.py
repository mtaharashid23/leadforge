"""Build tests/fixtures/dedupe/golden_pairs.json from real searches, with hand labels (2026-11-07).

Pairs: every Google Maps record vs OpenStreetMap record within 150 m whose names share anything
(name similarity >= 0.3), plus the 40 hardest Google-vs-Google pairs within 150 m (different listings,
so different businesses). Labels for the Maps-vs-OSM pairs were set by inspecting names, distance and
address; two ambiguous pairs are marked "unsure" and left out of the gate.

    python scripts/build_golden_pairs.py 3 4
"""

from __future__ import annotations

import json
import math
import os
import sys
from itertools import combinations
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from leadforge.resolve import fuzzy

# (google name, osm name, distance bucket) -> label. Inspected by hand.
LABELS = {
    ("VIP Fitness", "VIP Fitness"): "same",
    ("Meezan Bank - Urdu Bazar Branch", "Meezan Bank - Urdu Bazar Branch"): "same",
    ("Meezan Bank - PNSC Branch", "Meezan Bank P.N.S.C Branch"): "same",
    ("Summit Bank", "Summit Bank"): "same",
    ("The Bank Of Punjab", "The Bank of Punjab"): "same",
    ("Allied Bank Ltd. (ABL)", "Allied Bank Ltd. (ABL)"): "same",
    ("Ems Fitness by ZK", "EMS Fitness By ZK"): "same",
    ("State Bank Of Pakistan (Bolton Market).", "State Bank Of Pakistan"): "same",
    ("Apna Microfinance Bank", "Apna Bank"): "same",
    ("Askari Bank Ltd. (AKBL)", "Askari bank"): "unsure",
    ("State Bank Of Pakistan (Bolton Market).", "State Bank Library Building"): "different",
    ("Allied Bank Ltd. (ABL)", "Bank Al-Habib"): "different",
    ("State Bank of Pakistan", "Burj Bank"): "different",
    ("Meezan Bank - Urdu Bazar Branch", "Askari Bank Urdu Bazar Branch"): "different",
    ("The Bank Of Punjab", "Burj Bank Limited"): "different",
    ("Askari Bank Ltd. (AKBL)", "Apna Bank"): "different",
}
# The State Bank of Pakistan campus has several OSM features; within 70 m they are the same institution,
# farther than that it is unclear which building is meant.
SBP = ("State Bank of Pakistan", "State Bank of Pakistan")


def dist_m(a, b) -> float:
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b["lng"] - a["lng"]) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def main() -> int:
    ids = [int(a) for a in sys.argv[1:]] or [3, 4]
    conn = psycopg.connect(os.environ.get("DATABASE_URL", "postgresql://leadforge:leadforge_dev@db:5432/leadforge"), row_factory=dict_row)
    rows = conn.execute(
        """SELECT DISTINCT sr.source, sr.source_id, sr.payload->>'name' AS name, (sr.payload->>'lat')::float AS lat,
                  (sr.payload->>'lng')::float AS lng, sr.payload->>'address' AS address
             FROM source_records sr JOIN business_sources bs ON bs.source_record_id = sr.id
             JOIN search_business sb ON sb.business_id = bs.business_id WHERE sb.search_id = ANY(%(ids)s)
           UNION
           SELECT DISTINCT sr.source, sr.source_id, sr.payload->>'name', (sr.payload->>'lat')::float, (sr.payload->>'lng')::float,
                  sr.payload->>'address'
             FROM merge_log ml, jsonb_array_elements_text(ml.snapshot->'merged_sources') x
             JOIN source_records sr ON sr.id = x::bigint WHERE ml.search_id = ANY(%(ids)s)""",
        {"ids": ids},
    ).fetchall()
    g = [r for r in rows if r["source"] == "google_maps" and r["lat"] is not None]
    o = [r for r in rows if r["source"] == "osm" and r["lat"] is not None]
    pairs = []
    for a in g:
        for b in o:
            d = dist_m(a, b)
            if d > fuzzy.MAX_DISTANCE_M or fuzzy.name_similarity(a["name"], b["name"]) < 0.3:
                continue
            label = LABELS.get((a["name"], b["name"]))
            if (a["name"], b["name"]) == SBP:
                label = "same" if d <= 70 else "unsure"
            if label is None:
                print("UNLABELLED", a["name"], "|", b["name"], round(d))
                continue
            pairs.append({"a": a["name"], "b": b["name"], "a_addr": a["address"], "b_addr": b["address"], "dist_m": round(d, 1),
                          "label": label, "kind": "maps-osm"})
    hard = []
    for a, b in combinations(g, 2):
        d = dist_m(a, b)
        if d <= fuzzy.MAX_DISTANCE_M and a["name"].lower() != b["name"].lower():
            hard.append((fuzzy.name_similarity(a["name"], b["name"]) - d / 1000, {"a": a["name"], "b": b["name"], "a_addr": a["address"],
                         "b_addr": b["address"], "dist_m": round(d, 1), "label": "different", "kind": "google-google"}))
    pairs += [p for _, p in sorted(hard, key=lambda t: -t[0])[:40]]
    out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "dedupe" / "golden_pairs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"source": f"searches {ids}, labelled 2026-11-07", "pairs": pairs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(pairs)} pairs -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
