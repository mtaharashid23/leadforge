"""Phase 2 gate as a regression test: fuzzy matcher on hand-labelled real pairs (tests/fixtures/dedupe)."""

from __future__ import annotations

import json
from pathlib import Path

from leadforge.resolve import fuzzy

FIX = Path(__file__).parent / "fixtures" / "dedupe" / "golden_pairs.json"


def _score(p: dict) -> float:
    known = bool((p.get("a_addr") or "").strip() and (p.get("b_addr") or "").strip())
    return fuzzy.score(name_sim=fuzzy.name_similarity(p["a"], p["b"]), dist_m=p["dist_m"],
                       addr_sim=fuzzy.similarity(p.get("a_addr"), p.get("b_addr")), same_contact=False, addr_known=known)


def test_golden_pairs_meet_the_phase2_gate():
    pairs = json.loads(FIX.read_text(encoding="utf-8"))["pairs"]
    same = [p for p in pairs if p["label"] == "same"]
    different = [p for p in pairs if p["label"] == "different"]
    assert len(same) >= 10 and len(different) >= 30

    caught = [p for p in same if _score(p) >= fuzzy.REVIEW_AT]
    auto = [p for p in same if _score(p) >= fuzzy.AUTO_MERGE_AT]
    false_auto = [p for p in different if _score(p) >= fuzzy.AUTO_MERGE_AT]
    recall = len(caught) / len(same)
    precision = len(auto) / (len(auto) + len(false_auto))

    assert recall >= 0.90, [(p["a"], p["b"], _score(p)) for p in same if p not in caught]
    assert precision >= 0.98, [(p["a"], p["b"], _score(p)) for p in false_auto]
