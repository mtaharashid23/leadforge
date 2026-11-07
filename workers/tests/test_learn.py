"""Feedback learning (Phase 3 plan Task 4)."""

from __future__ import annotations

import json
import math

from leadforge.common.models import SourceRecord
from leadforge.resolve.merge import upsert_business
from leadforge.runner.main import run_once
from leadforge.scoring import learn


def test_features_are_explainable():
    biz = {"primary_category": "Dental clinic", "categories": ["Dentist"], "website": "https://x.pk",
           "tech": [{"name": "WordPress", "category": "cms"}, {"name": "Calendly", "category": "booking"}],
           "site_audit": {"issues": []}, "rating": 4.6, "email_verdict": "likely_valid"}
    f = learn.features(biz, ["google_maps", "osm"])
    assert {"cat:dental", "cat:clinic", "cat:dentist", "site:yes", "tech:wordpress", "booking:yes", "rating:high",
            "src:google_maps", "src:osm", "email:yes"} == set(f)


def test_weights_are_log_odds_against_the_workspace_baseline_and_adjustment_is_capped():
    rows = [("keep", ["cat:salon"])] * 3 + [("reject", ["cat:salon"])] + [("maybe", ["cat:salon"])] + [("reject", ["cat:x"])]
    w = learn.weights(rows)
    g, b = 3 + 0.5, 2 + 0.5  # a maybe counts half good, half bad
    p = (g + 1) / (g + b + 2)
    odds = lambda x, y: math.log((x + 2 * p) / (y + 2 * (1 - p)))  # noqa: E731
    assert w["cat:salon"] == round(odds(3.5, 1.5) - odds(g, b), 4)
    adj, top = learn.adjustment(["cat:salon", "cat:x"], {"cat:salon": 9.0, "cat:x": 0.01})
    assert adj == 10.0 and top == [("cat:salon", 9.0)]


def test_no_model_without_both_good_and_bad_examples(conn, workspace_id):
    """Live (Karachi, 24 keep / 6 maybe / 0 reject): with nothing bad to compare against, every rare
    feature looked worse than average and a kept lead got -10. Held-out check: AUC 0.37 before, 0.70 after."""
    assert learn.weights([("keep", ["cat:cleaning"])] * 6 + [("keep", ["cat:recruiter", "cat:cleaning"])]) == {}
    assert learn.weights([("keep", ["cat:a"])] * 6 + [("maybe", ["cat:b"])]) == {}  # one maybe = half bad: not enough
    assert learn.weights([("keep", ["cat:a"])] * 6 + [("maybe", ["cat:b"])] * 4) != {}
    conn.execute("INSERT INTO feedback_models (workspace_id, profile_id, labels, weights) VALUES (%s, 7, 9, '{}'), (%s, 0, 12, '{\"cat:x\": 1}')",
                 (workspace_id, workspace_id))
    m = learn.model_for(conn, workspace_id, 7)
    assert m["scope"] == "workspace" and m["weights"] == {"cat:x": 1}


def test_a_feature_every_lead_has_learns_nothing():
    """Most leads come from Google Maps; with mostly-keep labels the old formula gave every lead a bonus
    for that. Weights are relative to the workspace's own keep rate, so only telling features move."""
    rows = [("keep", ["src:google_maps", "cat:embroidery"])] * 6 + [("reject", ["src:google_maps", "cat:cosmetics"])] * 2
    w = learn.weights(rows)
    assert abs(w["src:google_maps"]) < 0.05
    assert w["cat:embroidery"] > 0.1 and w["cat:cosmetics"] < -0.5


def test_exclusions_are_only_suggested_after_three_rejects_and_no_keep():
    rows = [("reject", ["cat:wholesale"])] * 3 + [("reject", ["cat:printing"])] * 3 + [("keep", ["cat:printing"])]
    assert learn.suggested_exclusions(rows) == ["wholesale"]


def _lead(conn, ws, sid, i, cat, website=None):
    bid, _ = upsert_business(conn, ws, sid, SourceRecord(source="google_maps", source_id=f"0x7:0x{i}", name=f"Biz {i}",
                             categories=[cat], lat=24.86 + i * 0.001, lng=67.0, website=website, rating=4.5,
                             extra={"place_id": f"ChIJ{i:024d}"}), "PK")
    return bid


def test_labels_retrain_and_rescore_the_workspace(conn, workspace_id):
    params = {"keywords": ["embroidery shop"], "lat": 24.86, "lng": 67.0, "radius_km": 3, "country": "PK", "sources": ["maps"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','done',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    keeps = [_lead(conn, workspace_id, sid, i, "Embroidery service") for i in range(4)]
    rejects = [_lead(conn, workspace_id, sid, 10 + i, "Fabric wholesaler") for i in range(3)]
    fresh_good = _lead(conn, workspace_id, sid, 20, "Embroidery service")
    fresh_bad = _lead(conn, workspace_id, sid, 21, "Fabric wholesaler")
    from leadforge.runner.searches import rescore
    for bid in [*keeps, *rejects, fresh_good, fresh_bad]:
        rescore(conn, bid, params)
    before = {r["id"]: r["score"] for r in conn.execute("SELECT id, score FROM businesses")}
    assert before[fresh_good] > 0 and before[fresh_bad] > 0
    for bid, label in [*[(b, "keep") for b in keeps], *[(b, "reject") for b in rejects]]:
        conn.execute("INSERT INTO lead_feedback (workspace_id, business_id, search_id, label, created_at, updated_at) VALUES (%s,%s,%s,%s,now(),now())",
                     (workspace_id, bid, sid, label))
    conn.execute("INSERT INTO worker_jobs (workspace_id, type, payload, created_at, updated_at) VALUES (%s,'feedback.learn',%s,now(),now())",
                 (workspace_id, json.dumps({"profile_id": None})))

    run_once(conn, "w1")

    model = conn.execute("SELECT labels, suggested_exclusions, changes FROM feedback_models WHERE workspace_id=%s", (workspace_id,)).fetchone()
    assert model["labels"] == 7 and model["suggested_exclusions"] == ["fabric", "wholesaler"] and model["changes"]
    after = {r["id"]: (r["score"], r["score_breakdown"]) for r in conn.execute("SELECT id, score, score_breakdown FROM businesses")}
    assert after[fresh_good][0] > before[fresh_good] and after[fresh_bad][0] < before[fresh_bad]
    learned = after[fresh_bad][1]["learned"]
    assert learned["adjustment"] < 0 and learned["scope"] == "workspace" and learned["labels"] == 7


def test_no_adjustment_below_five_labels(conn, workspace_id):
    conn.execute("INSERT INTO feedback_models (workspace_id, profile_id, labels, weights) VALUES (%s, 0, 4, '{\"cat:x\": 3}')", (workspace_id,))
    assert learn.model_for(conn, workspace_id, None) is None
