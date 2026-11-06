"""Foursquare OS Places connector on a tiny local parquet (Phase 2 plan Task 8)."""

from __future__ import annotations

import json

import duckdb
import pytest

from leadforge.connectors.fsq import query as fsq
from leadforge.jobs import fsq_area
from leadforge.runner.main import run_once


@pytest.fixture
def extract(tmp_path, monkeypatch):
    path = tmp_path / "PK.parquet"
    con = duckdb.connect()
    con.execute("""CREATE TABLE p (fsq_place_id VARCHAR, name VARCHAR, latitude DOUBLE, longitude DOUBLE, address VARCHAR,
                   locality VARCHAR, region VARCHAR, postcode VARCHAR, country VARCHAR, tel VARCHAR, website VARCHAR,
                   email VARCHAR, fsq_category_labels VARCHAR[], date_closed DATE)""")
    rows = [
        ("f1", "Iron Paradise Gym", 33.6938, 73.0652, "F-7 Markaz", "Islamabad", "ICT", "44000", "PK", "+92 51 2650001", "https://ironparadise.pk", None, ["Sports and Recreation > Gym and Studio > Gym"], None),
        ("f2", "Shape Up Fitness", 33.6950, 73.0660, None, "Islamabad", None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Fitness Studio"], None),
        ("f3", "Closed Gym", 33.6939, 73.0653, None, None, None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Gym"], "2024-01-01"),
        ("f4", "Far Gym", 33.80, 73.20, None, None, None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Gym"], None),
        ("f5", "Savour Foods", 33.6940, 73.0655, None, None, None, None, "PK", None, None, None, ["Dining and Drinking > Restaurant"], None),
    ]
    con.executemany("INSERT INTO p VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.execute(f"COPY p TO '{path.as_posix()}' (FORMAT PARQUET)")
    con.close()
    monkeypatch.setattr(fsq, "DATA_DIR", tmp_path)
    return path


def test_search_matches_name_or_category_inside_circle_open_only(extract):
    recs = fsq.search("PK", 33.6938, 73.0652, 1000, ["gym"])
    by = {r.source_id: r for r in recs}
    assert set(by) == {"f1", "f2"}  # f2 matches on its category ("Gym and Studio"); closed and far ones are dropped
    assert by["f1"].categories == ["Gym"] and by["f1"].address == "F-7 Markaz, Islamabad, ICT, 44000"
    assert by["f1"].source == "fsq" and by["f1"].phone_raw == "+92 51 2650001"
    assert fsq.available("pk") and not fsq.available("AE")


def test_phrase_keywords_match_on_their_distinctive_words(extract):
    assert fsq.match_words(["beauty salon", "Fitness Center"]) == ["beauty salon", "beauty", "salon", "fitness center", "fitness"]
    recs = fsq.search("PK", 33.6938, 73.0652, 1000, ["fitness center"])
    assert {r.source_id for r in recs} == {"f2"}  # "Shape Up Fitness": the phrase is absent, the word matches


def test_fsq_job_upserts_and_missing_extract_leaves_a_note(conn, workspace_id, extract):
    params = {"keywords": ["gym"], "lat": 33.6938, "lng": 73.0652, "radius_km": 1, "country": "PK", "sources": ["fsq"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s,'leads',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'search.orchestrate',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid})))
    run_once(conn, "w1")  # orchestrate -> fsq.area
    assert [j["type"] for j in conn.execute("SELECT type FROM worker_jobs WHERE search_id=%s AND status='queued'", (sid,))] == ["fsq.area"]
    run_once(conn, "w1")
    rows = conn.execute("SELECT name, fsq_id, provenance FROM businesses ORDER BY name").fetchall()
    assert [(r["name"], r["fsq_id"]) for r in rows] == [("Iron Paradise Gym", "f1"), ("Shape Up Fitness", "f2")]
    assert rows[0]["provenance"]["name"]["source"] == "fsq"

    conn.execute("UPDATE searches SET params = jsonb_set(params, '{country}', '\"AE\"') WHERE id = %s", (sid,))
    conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'fsq.area',%s,now(),now())",
                 (workspace_id, sid, json.dumps({"search_id": sid})))
    run_once(conn, "w1")
    assert "not downloaded" in conn.execute("SELECT progress->>'fsq_note' AS n FROM searches WHERE id=%s", (sid,)).fetchone()["n"]
