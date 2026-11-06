"""Saved searches on a schedule + new-only (Phase 3 plan Task 6)."""

from __future__ import annotations

import json

from leadforge.common.models import SourceRecord
from leadforge.resolve.merge import upsert_business
from leadforge.runner import schedules, searches

PARAMS = {"keywords": ["bakery"], "lat": 41.01, "lng": 28.97, "radius_km": 1, "country": "TR", "sources": ["osm"]}


def _saved(conn, ws, due=True, profile_id=None):
    return conn.execute(
        f"""INSERT INTO saved_searches (workspace_id, name, params, profile_id, frequency, next_run_at, created_at, updated_at)
            VALUES (%s, 'Istanbul bakeries', %s, %s, 'weekly', now() {'- interval '"'"'1 minute'"'"'' if due else '+ interval '"'"'1 day'"'"''}, now(), now()) RETURNING id""",
        (ws, json.dumps(PARAMS), profile_id),
    ).fetchone()["id"]


def test_due_saved_search_starts_one_run_with_the_current_profile(conn, workspace_id):
    pid = conn.execute("""INSERT INTO niche_profiles (workspace_id, slug, name, keywords, synonyms, version, created_at, updated_at)
                          VALUES (%s, 'b', 'Bakeries', '["bakery"]', '["firin"]', 3, now(), now()) RETURNING id""", (workspace_id,)).fetchone()["id"]
    sid = _saved(conn, workspace_id, profile_id=pid)
    _saved(conn, workspace_id, due=False)

    started = schedules.run_due(conn)
    again = schedules.run_due(conn)

    assert len(started) == 1 and again == []
    s = conn.execute("SELECT * FROM searches WHERE id = %s", (started[0],)).fetchone()
    assert s["saved_search_id"] == sid and s["params"]["profile"]["synonyms"] == ["firin"] and s["params"]["profile"]["version"] == 3
    assert conn.execute("SELECT type FROM worker_jobs WHERE search_id = %s", (started[0],)).fetchone()["type"] == "search.orchestrate"
    row = conn.execute("SELECT last_search_id, next_run_at > now() + interval '6 days' AS later FROM saved_searches WHERE id = %s", (sid,)).fetchone()
    assert row["last_search_id"] == started[0] and row["later"]


def test_rerun_marks_only_never_seen_businesses_as_new(conn, workspace_id):
    def run(names):
        sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                           (workspace_id, json.dumps(PARAMS))).fetchone()["id"]
        for i, n in names:
            upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id=f"node/{i}", name=n, categories=["bakery"],
                                                                 lat=41.01 + i * 0.0005, lng=28.97, extra={}), "TR")
        conn.execute("INSERT INTO worker_jobs (workspace_id, search_id, type, payload, status, created_at, updated_at) VALUES (%s,%s,'ai.fit','{}','done',now(),now()), (%s,%s,'resolve.fuzzy','{}','done',now(),now()), (%s,%s,'coverage.compute','{}','done',now(),now()), (%s,%s,'coverage.boost','{}','done',now(),now())",
                     (workspace_id, sid, workspace_id, sid, workspace_id, sid, workspace_id, sid))
        assert searches.maybe_finish(conn, sid)
        return sid

    first = run([(1, "Simit Sarayı"), (2, "Fırın Ekmek")])
    second = run([(1, "Simit Sarayı"), (2, "Fırın Ekmek"), (3, "Yeni Fırın")])

    p1 = conn.execute("SELECT progress FROM searches WHERE id=%s", (first,)).fetchone()["progress"]
    p2 = conn.execute("SELECT progress FROM searches WHERE id=%s", (second,)).fetchone()["progress"]
    assert p1["new_count"] == 2 and p2["new_count"] == 1
    new = [r["name"] for r in conn.execute("""SELECT b.name FROM search_business sb JOIN businesses b ON b.id = sb.business_id
                                               WHERE sb.search_id = %s AND sb.is_new""", (second,))]
    assert new == ["Yeni Fırın"]
