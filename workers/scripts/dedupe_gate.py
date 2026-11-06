"""Phase 2 gate: fuzzy dedupe precision / recall on golden pairs taken from real searches.

Positives (same business, ground truth): one lead holding records from two different discovery sources
(Google Maps + OSM/Foursquare) that the exact resolver joined on a shared phone, website or id. We
re-score each such pair with the fuzzy matcher *without* the shared phone/website signal, so the test
measures what name + distance + address alone would catch.

Negatives (different businesses, ground truth): two Google Maps listings within 150 m of each other;
Google keeps them as separate places. We score them with the conflict guard switched off, so the score
itself is tested, not just the "never auto-merge two Google ids" rule.

    python scripts/dedupe_gate.py [search_id ...]      (default: all leads searches)

Writes the labelled pairs to tests/fixtures/dedupe/golden_pairs.json so the numbers are reproducible.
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
from leadforge.resolve.normalize import name_norm

DISCOVERY = ("google_maps", "osm", "fsq")


def dist_m(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def score_pair(x: dict, y: dict) -> dict:
    d = dist_m((x["lat"], x["lng"]), (y["lat"], y["lng"]))
    name_sim = fuzzy.name_similarity(x["name"], y["name"])
    addr_sim = fuzzy.similarity(x.get("address"), y.get("address"))
    known = bool((x.get("address") or "").strip() and (y.get("address") or "").strip())
    s = fuzzy.score(name_sim=name_sim, dist_m=d, addr_sim=addr_sim, same_contact=False, addr_known=known) if d <= fuzzy.MAX_DISTANCE_M else 0.0
    return {"a": x["name"], "b": y["name"], "dist_m": round(d, 1), "name_sim": name_sim, "addr_sim": round(addr_sim, 3), "score": s}


def main() -> int:
    ids = [int(a) for a in sys.argv[1:]]
    conn = psycopg.connect(os.environ.get("DATABASE_URL", "postgresql://leadforge:leadforge_dev@db:5432/leadforge"), row_factory=dict_row)
    where = "AND sb.search_id = ANY(%(ids)s)" if ids else ""
    rows = conn.execute(
        f"""SELECT DISTINCT b.id AS business_id, sr.source, sr.source_id, sr.payload
              FROM search_business sb JOIN businesses b ON b.id = sb.business_id
              JOIN business_sources bs ON bs.business_id = b.id JOIN source_records sr ON sr.id = bs.source_record_id
             WHERE sr.source = ANY(%(src)s) {where}""",
        {"src": list(DISCOVERY), "ids": ids},
    ).fetchall()
    by_biz: dict[int, list[dict]] = {}
    for r in rows:
        p = r["payload"]
        if p.get("lat") is None:
            continue
        by_biz.setdefault(r["business_id"], []).append({"source": r["source"], "name": p["name"], "lat": p["lat"], "lng": p["lng"], "address": p.get("address")})

    positives = []
    for recs in by_biz.values():
        g = [r for r in recs if r["source"] == "google_maps"]
        others = [r for r in recs if r["source"] != "google_maps"]
        if g and others:
            positives.append(score_pair(g[0], others[0]))

    google = [(bid, next(r for r in recs if r["source"] == "google_maps")) for bid, recs in by_biz.items() if any(r["source"] == "google_maps" for r in recs)]
    negatives = []
    for (ia, a), (ib, b) in combinations(google, 2):
        if abs(a["lat"] - b["lat"]) > 0.0015 or abs(a["lng"] - b["lng"]) > 0.0018:
            continue
        if dist_m((a["lat"], a["lng"]), (b["lat"], b["lng"])) <= fuzzy.MAX_DISTANCE_M and name_norm(a["name"]) != name_norm(b["name"]):
            negatives.append(score_pair(a, b))

    caught = [p for p in positives if p["score"] >= fuzzy.REVIEW_AT]
    auto_tp = [p for p in positives if p["score"] >= fuzzy.AUTO_MERGE_AT]
    auto_fp = [n for n in negatives if n["score"] >= fuzzy.AUTO_MERGE_AT]
    review_fp = [n for n in negatives if fuzzy.REVIEW_AT <= n["score"] < fuzzy.AUTO_MERGE_AT]
    recall = len(caught) / len(positives) if positives else float("nan")
    precision = len(auto_tp) / (len(auto_tp) + len(auto_fp)) if (auto_tp or auto_fp) else float("nan")

    print(f"positives (same business, 2 sources): {len(positives)}")
    print(f"  caught (score >= {fuzzy.REVIEW_AT}: merge or review): {len(caught)}  -> recall {recall:.1%}  (gate >= 90%)")
    print(f"  auto-merge band (>= {fuzzy.AUTO_MERGE_AT}): {len(auto_tp)}")
    print(f"negatives (different Google listings within 150 m): {len(negatives)}")
    print(f"  would auto-merge on score alone: {len(auto_fp)}  -> auto-merge precision {precision:.1%}  (gate >= 98%)")
    print(f"  would land in review: {len(review_fp)}")
    for p in sorted(positives, key=lambda p: p["score"])[:12]:
        if p["score"] < fuzzy.REVIEW_AT:
            print(f"  MISS {p['score']:.2f} d{p['dist_m']:>6} n{p['name_sim']:.2f} | {p['a'][:36]} | {p['b'][:36]}")
    for n in sorted(negatives, key=lambda n: -n["score"])[:6]:
        print(f"  NEG  {n['score']:.2f} d{n['dist_m']:>6} n{n['name_sim']:.2f} | {n['a'][:36]} | {n['b'][:36]}")

    out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "dedupe" / "golden_pairs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"positives": positives, "negatives": negatives}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if positives and recall >= 0.9 and (precision != precision or precision >= 0.98) else 1


if __name__ == "__main__":
    sys.exit(main())
