"""Buying signals and the Timing dimension (Phase 4 plan Task 1, spec §10)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from leadforge import signals
from leadforge.common.models import SourceRecord
from leadforge.resolve.merge import upsert_business
from leadforge.runner import searches
from leadforge.scoring.score import score

NOW = datetime(2026, 11, 7, tzinfo=timezone.utc)
BIZ = {"name": "Stitch House", "categories": ["Embroidery shop"], "website": "https://stitch.pk", "enrich_note": None,
       "site_audit": {"issues": []}, "rating": 4.6, "review_count": None}


def sig(kind="hiring", days=None, summary="Hiring: machine operator"):
    return {"kind": kind, "source": "site", "summary": summary, "evidence_url": "https://stitch.pk/careers",
            "observed_at": None if days is None else NOW - timedelta(days=days)}


def test_recent_signal_scores_timing_with_age_decay():
    for days, want in [(3, 5), (14, 5), (30, 4), (45, 4), (90, 3), (120, 3)]:
        r = score(BIZ, [], ["embroidery shop"], signals=[sig(days=days)], now=NOW)
        assert r.parts["timing"] == want, days
        assert "timing" in r.measured and "Hiring: machine operator" in r.reasons["timing"]


def test_best_recent_signal_wins():
    r = score(BIZ, [], ["embroidery shop"], signals=[sig(days=100), sig("new_listing", days=10, summary="Listed 10 days ago")], now=NOW)
    assert r.parts["timing"] == 5 and r.reasons["timing"].startswith("Listed 10 days ago")


def test_old_or_undated_signals_never_pull_a_lead_down():
    """A weak Timing value would rank a lead below one with no signal at all (renormalisation), so only
    signals from the last 120 days score; older and undated ones are kept as evidence."""
    base = score(BIZ, [], ["embroidery shop"], now=NOW)
    for s in (sig(days=400), sig(days=None)):
        r = score(BIZ, [], ["embroidery shop"], signals=[s], now=NOW)
        assert r.parts["timing"] is None and r.total == base.total
        assert "not recent" in r.reasons["timing"] or "undated" in r.reasons["timing"]
    assert base.parts["timing"] is None and base.reasons["timing"] == "no buying signal found yet"


def test_non_timing_kinds_do_not_score_timing():
    r = score(BIZ, [], ["embroidery shop"], signals=[sig("reviews", days=2, summary="12 reviews on site")], now=NOW)
    assert r.parts["timing"] is None


def _business(conn, workspace_id):
    params = {"keywords": ["embroidery shop"], "lat": 31.56, "lng": 74.31, "radius_km": 2, "country": "PK", "sources": ["osm"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','done',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    bid, _ = upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id="node/7", name="Stitch House",
                             categories=["Embroidery shop"], lat=31.56, lng=74.31, extra={}), "PK")
    return bid, params


def test_record_upserts_one_row_per_evidence_and_rescore_uses_it(conn, workspace_id):
    bid, params = _business(conn, workspace_id)
    searches.rescore(conn, bid, params)
    before = conn.execute("SELECT score, score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert before["score_breakdown"]["dims"]["timing"] is None

    recent = datetime.now(timezone.utc) - timedelta(days=5)
    for _ in range(2):  # same evidence twice -> one row
        signals.record(conn, workspace_id, bid, "hiring", "site", key="https://stitch.pk/careers#operator",
                       summary="Hiring: machine operator", observed_at=recent, evidence_url="https://stitch.pk/careers",
                       data={"title": "Machine operator"})
    assert conn.execute("SELECT count(*) AS n FROM business_signals WHERE business_id=%s", (bid,)).fetchone()["n"] == 1

    searches.rescore(conn, bid, params)
    after = conn.execute("SELECT score, score_breakdown FROM businesses WHERE id=%s", (bid,)).fetchone()
    assert after["score_breakdown"]["dims"]["timing"] == 5 and after["score"] > before["score"]
    assert signals.for_business(conn, bid)[0]["summary"] == "Hiring: machine operator"
