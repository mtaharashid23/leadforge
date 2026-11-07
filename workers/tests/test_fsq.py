"""Foursquare OS Places connector on a tiny local parquet (Phase 2 plan Task 8)."""

from __future__ import annotations

import json

import duckdb
import pytest

from leadforge.connectors.fsq import extract as extract_mod
from leadforge.connectors.fsq import query as fsq
from leadforge.jobs import fsq_area
from leadforge.runner.main import run_once


@pytest.fixture
def extract(tmp_path, monkeypatch):
    path = tmp_path / "PK.parquet"
    con = duckdb.connect()
    con.execute("""CREATE TABLE p (fsq_place_id VARCHAR, name VARCHAR, latitude DOUBLE, longitude DOUBLE, address VARCHAR,
                   locality VARCHAR, region VARCHAR, postcode VARCHAR, country VARCHAR, tel VARCHAR, website VARCHAR,
                   email VARCHAR, fsq_category_labels VARCHAR[], date_closed DATE, date_created DATE)""")
    rows = [
        ("f1", "Iron Paradise Gym", 33.6938, 73.0652, "F-7 Markaz", "Islamabad", "ICT", "44000", "PK", "+92 51 2650001", "https://ironparadise.pk", None, ["Sports and Recreation > Gym and Studio > Gym"], None, None),
        ("f2", "Shape Up Fitness", 33.6950, 73.0660, None, "Islamabad", None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Fitness Studio"], None, None),
        ("f3", "Closed Gym", 33.6939, 73.0653, None, None, None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Gym"], "2024-01-01", None),
        ("f4", "Far Gym", 33.80, 73.20, None, None, None, None, "PK", None, None, None, ["Sports and Recreation > Gym and Studio > Gym"], None, None),
        ("f5", "Savour Foods", 33.6940, 73.0655, None, None, None, None, "PK", None, None, None, ["Dining and Drinking > Restaurant"], None, None),
        ("f6", "Pesto", 33.6941, 73.0656, None, None, None, None, "PK", None, None, None, ["Dining and Drinking > Restaurant > Italian Restaurant"], None, None),
        ("f7", "Khan Motors", 33.6942, 73.0657, None, None, None, None, "PK", None, None, None, ["Business and Professional Services > Automotive Service > Automotive Repair Shop"], None, None),
        ("f8", "Shield Pest Control", 33.6943, 73.0658, None, None, None, None, "PK", None, None, None, ["Business and Professional Services > Home Improvement Service > Pest Control Service"], None, None),
    ]
    con.executemany("INSERT INTO p VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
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
    assert {r.source_id for r in recs} == {"f1", "f2"}  # "Shape Up Fitness": the word matches; "Gym" category: a known synonym
    assert "sport" not in fsq.category_words(["fitness center"])  # synonym phrases are never split into words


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


def test_latest_release_reads_newest_folder_and_falls_back():
    import httpx

    from leadforge.connectors.fsq import extract

    def ok(request):
        assert request.headers["authorization"] == "Bearer t0k"
        return httpx.Response(200, json=[{"path": "release/dt=2026-09-15"}, {"path": "release/dt=2026-10-15"}])

    assert extract.latest_release("t0k", transport=httpx.MockTransport(ok)) == "2026-10-15"
    assert extract.latest_release("t0k", transport=httpx.MockTransport(lambda r: httpx.Response(401))) == extract.FALLBACK_RELEASE


def test_first_search_in_a_country_downloads_its_extract_once(conn, workspace_id, extract, monkeypatch):
    from leadforge.connectors.fsq import extract as fx

    ae = extract.parent / "AE.parquet"
    calls = []

    def fake_download(country, token, release=None, *, keepalive=None, keepalive_every_s=20.0):
        calls.append((country, token))
        keepalive and keepalive()
        ae.write_bytes(extract.read_bytes())  # same tiny fixture, now as the AE extract
        return ae, 4, "2026-10-15"

    monkeypatch.setenv("HF_TOKEN", "t0k")
    monkeypatch.setattr(fx, "download", fake_download)
    params = {"keywords": ["gym"], "lat": 33.6938, "lng": 73.0652, "radius_km": 1, "country": "AE", "sources": ["fsq"]}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, params, created_at, updated_at) VALUES (%s,'leads',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    for _ in range(2):
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, created_at, updated_at) VALUES (%s,%s,'fsq.area',%s,now(),now())",
                     (workspace_id, sid, json.dumps({"search_id": sid})))
        run_once(conn, "w1")

    assert calls == [("AE", "t0k")]  # second job found a fresh extract
    assert conn.execute("SELECT count(*) AS n FROM businesses WHERE fsq_id IS NOT NULL").fetchone()["n"] == 2
    assert conn.execute("SELECT progress->>'fsq_note' AS n FROM searches WHERE id=%s", (sid,)).fetchone()["n"] is None


def test_stale_extract_is_refreshed(extract, monkeypatch):
    import os
    import time

    from leadforge.connectors.fsq import extract as fx

    assert not fx.is_stale(extract)
    old = time.time() - (fx.MAX_AGE_DAYS + 1) * 86400
    os.utime(extract, (old, old))
    assert fx.is_stale(extract)


def test_words_match_whole_words_and_trade_neutral_words_never_match_alone(extract):
    """Live gate run: "pest control" pulled in "Pesto" and "Budapest", and "ac repair" every car workshop."""
    assert fsq.match_words(["pest control", "ac repair", "promotional products", "custom embroidery"]) == [
        "pest control", "pest", "ac repair", "promotional products", "promotional", "custom embroidery", "embroidery"]
    recs = fsq.search("PK", 33.6938, 73.0652, 1000, ["pest control", "ac repair"])
    assert {r.source_id for r in recs} == {"f8"}
    assert {r.source_id for r in fsq.search("PK", 33.6938, 73.0652, 1000, ["gyms"])} == {"f1", "f2"}  # plural keyword still finds "Gym"


def test_listing_date_is_kept_and_old_extracts_without_it_still_work_but_count_as_stale(extract, tmp_path):
    """Phase 4 Task 3: 'newly opened' needs Foursquare's date_created; extracts made before it existed
    must keep working and be refreshed."""
    con = duckdb.connect()
    old = tmp_path / "OM.parquet"  # an extract from before date_created was kept
    con.execute(f"COPY (SELECT * EXCLUDE (date_created) FROM read_parquet('{extract.as_posix()}')) TO '{old.as_posix()}' (FORMAT PARQUET)")
    new = tmp_path / "AE.parquet"
    con.execute(f"""COPY (SELECT * REPLACE ('AE' AS country, DATE '2026-10-01' AS date_created) FROM read_parquet('{extract.as_posix()}')
                    WHERE fsq_place_id = 'f1') TO '{new.as_posix()}' (FORMAT PARQUET)""")
    con.close()

    recs = fsq.search("OM", 33.6938, 73.0652, 1000, ["gym"])
    assert recs and all(r.extra.get("date_created") is None for r in recs)
    assert extract_mod.is_stale(old) and not extract_mod.is_stale(extract)
    [r] = fsq.search("AE", 33.6938, 73.0652, 500, ["gym"])
    assert r.extra["date_created"] == "2026-10-01"


def test_junk_names_are_skipped(tmp_path, monkeypatch):
    """Live (Riyadh): user-made Foursquare places named "F", "M h" became leads (and "new listing" signals)."""
    path = tmp_path / "SA.parquet"
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES ('a', 'F'), ('b', 'M h'), ('c', 'كودو'), ('d', 'Ali Truck')) v(fsq_place_id, name))
                    TO '{tmp_path.as_posix()}/names.parquet' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT n.fsq_place_id, n.name, 24.69::DOUBLE AS latitude, 46.685::DOUBLE AS longitude, NULL::VARCHAR AS address,
                    NULL::VARCHAR AS locality, NULL::VARCHAR AS region, NULL::VARCHAR AS postcode, 'SA' AS country, NULL::VARCHAR AS tel,
                    NULL::VARCHAR AS website, NULL::VARCHAR AS email, ['Dining and Drinking > Food Truck'] AS fsq_category_labels,
                    NULL::DATE AS date_closed, NULL::VARCHAR AS date_created FROM read_parquet('{tmp_path.as_posix()}/names.parquet') n)
                    TO '{path.as_posix()}' (FORMAT PARQUET)""")
    con.close()
    monkeypatch.setattr(fsq, "DATA_DIR", tmp_path)
    assert sorted(r.name for r in fsq.search("SA", 24.69, 46.685, 500, ["food truck"])) == ["Ali Truck", "كودو"]


def test_trade_synonyms_match_categories_but_never_names(tmp_path):
    """Live (Leeds florists): Foursquare files florists under "Flower Store", so "florist" found 1 of 25."""
    path = tmp_path / "GB.parquet"
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES ('a', 'Dotties', 'Retail > Flower Store'), ('b', 'Sarah''s Florists', 'Retail > Gift Store'),
                    ('c', 'Flowers Bar', 'Dining and Drinking > Bar'), ('d', 'Petal Cafe', 'Dining and Drinking > Cafe')) v(fsq_place_id, name, cat))
                    TO '{tmp_path.as_posix()}/rows.parquet' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT r.fsq_place_id, r.name, 53.797::DOUBLE AS latitude, -1.543::DOUBLE AS longitude, NULL::VARCHAR AS address,
                    NULL::VARCHAR AS locality, NULL::VARCHAR AS region, NULL::VARCHAR AS postcode, 'GB' AS country, NULL::VARCHAR AS tel,
                    NULL::VARCHAR AS website, NULL::VARCHAR AS email, [r.cat] AS fsq_category_labels,
                    NULL::DATE AS date_closed, NULL::VARCHAR AS date_created FROM read_parquet('{tmp_path.as_posix()}/rows.parquet') r)
                    TO '{path.as_posix()}' (FORMAT PARQUET)""")
    con.close()
    assert "flowers" in fsq.category_words(["Florist"])  # matches "Flower Store" (singular or plural)
    assert sorted(r.name for r in fsq.search("GB", 53.797, -1.543, 500, ["florist"], path=path)) == ["Dotties", "Sarah's Florists"]
