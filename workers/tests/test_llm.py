"""Free-AI gateway and tasks (Phase 3 plan Task 2). Providers are mocked; nothing leaves the machine."""

from __future__ import annotations

import json

import httpx
import pytest

from leadforge.llm import gateway, tasks
from leadforge.llm.scrub import scrub
from leadforge.runner.main import run_once


def chat(content: str, status: int = 200, headers: dict | None = None):
    return httpx.Response(status, headers=headers or {}, json={
        "choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 12, "completion_tokens": 5}})


def test_off_by_default_returns_none_without_network():
    assert gateway.mode() == "off" and gateway.providers() == []
    assert gateway.complete_json("t", "s", "u", ["x"], transport=httpx.MockTransport(lambda r: pytest.fail("network used"))) is None


def test_scrub_removes_contacts():
    out = scrub("Mail info@acme.pk or call +92 300 1234567, see https://acme.pk/x?utm=1&e=a@b.c")
    assert "@" not in out and "1234567" not in out and "utm" not in out and "https://acme.pk/x" in out


def test_success_is_cached_and_logged(conn, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "api")
    monkeypatch.setenv("GROQ_API_KEY", "gk")
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer gk" and request.url.host == "api.groq.com"
        return chat('```json\n{"keywords": ["a", "b"]}\n```')

    t = httpx.MockTransport(handler)
    first = gateway.complete_json("expand_keywords", "sys", "call +92 300 1234567", ["keywords"], conn=conn, transport=t)
    again = gateway.complete_json("expand_keywords", "sys", "call +92 300 1234567", ["keywords"], conn=conn, transport=t)

    assert first == again == {"keywords": ["a", "b"]} and len(sent) == 1
    assert "1234567" not in sent[0]["messages"][1]["content"]  # scrubbed before leaving
    rows = conn.execute("SELECT ok, cached, provider, prompt_tokens FROM llm_usage ORDER BY id").fetchall()
    assert [(r["ok"], r["cached"], r["provider"]) for r in rows] == [(True, False, "groq"), (True, True, "groq")]


def test_rate_limit_moves_to_next_provider_and_bad_json_retries(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "api")
    monkeypatch.setenv("GROQ_API_KEY", "gk")
    monkeypatch.setenv("GEMINI_API_KEY", "mk")
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "api.groq.com":
            return chat("", 429, {"retry-after": "60"})
        return chat("sure! here you go") if calls.count(request.url.host) == 1 else chat('{"fit": 4, "reason": "embroidery shop"}')

    out = gateway.complete_json("classify_fit", "s", "u", ["fit", "reason"], transport=httpx.MockTransport(handler))
    assert out == {"fit": 4, "reason": "embroidery shop"}
    assert calls == ["api.groq.com", "generativelanguage.googleapis.com", "generativelanguage.googleapis.com"]
    # groq is cooling down now: the next call goes straight to gemini
    calls.clear()
    gateway.complete_json("classify_fit", "s", "u2", ["fit", "reason"], transport=httpx.MockTransport(handler))
    assert calls[0] == "generativelanguage.googleapis.com"


def test_rule_suggestions_are_multilingual_and_skip_existing():
    out = tasks.rule_suggestions(["dentist"], ["dentist", "dental clinic"])
    assert "zahnarzt" in out and "dentista" in out and "dental" in out
    assert "dentist" not in out


def test_profile_suggest_job_stores_rule_suggestions_when_ai_is_off(conn, workspace_id):
    pid = conn.execute("""INSERT INTO niche_profiles (workspace_id, slug, name, keywords, synonyms, created_at, updated_at)
                          VALUES (%s, 'gyms', 'Gyms', '["gym"]', '[]', now(), now()) RETURNING id""", (workspace_id,)).fetchone()["id"]
    conn.execute("INSERT INTO worker_jobs (workspace_id, type, payload, created_at, updated_at) VALUES (%s, 'profile.suggest', %s, now(), now())",
                 (workspace_id, json.dumps({"profile_id": pid, "country": "DE"})))
    run_once(conn, "w1")
    sug = conn.execute("SELECT suggestions FROM niche_profiles WHERE id=%s", (pid,)).fetchone()["suggestions"]
    assert sug["ai_status"] == "off" and "fitness" in sug["rules"] and "fitnessstudio" in sug["rules"] and sug["ai"] == []


def test_ai_fit_post_stage_overrides_unsure_rule_fit(conn, workspace_id, monkeypatch):
    from leadforge.common.models import SourceRecord
    from leadforge.resolve.merge import upsert_business
    from leadforge.runner import searches

    monkeypatch.setenv("LLM_MODE", "local")
    monkeypatch.setenv("LOCAL_LLM_URL", "http://ollama:11434/v1")
    params = {"keywords": ["embroidery shop"], "lat": 25.2, "lng": 55.27, "radius_km": 1, "country": "AE", "sources": ["osm"],
              "profile": {"id": 1, "name": "E", "offer": "Embroidery digitizing", "synonyms": [], "exclusions": [], "need_signals": []}}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    bid, _ = upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id="node/1", name="Gulf Uniforms Trading",
                             categories=["clothes"], lat=25.2, lng=55.27, extra={}), "AE")
    searches.rescore(conn, bid, params)
    assert conn.execute("SELECT score_breakdown->'dims'->>'fit' AS f FROM businesses").fetchone()["f"] == "0"

    real_client = httpx.Client
    monkeypatch.setattr(gateway.httpx, "Client", lambda **kw: real_client(**{**kw, "transport": httpx.MockTransport(
        lambda r: chat('{"fit": 4, "reason": "uniform maker, likely outsources embroidery"}'))}))
    searches.maybe_finish(conn, sid)
    run_once(conn, "w1")  # ai.fit

    b = conn.execute("SELECT ai_fit, score_breakdown FROM businesses").fetchone()
    assert b["ai_fit"]["fit"] == 4 and b["score_breakdown"]["dims"]["fit"] == 4
    assert b["score_breakdown"]["reasons"]["fit"].startswith("AI:")


def test_ai_fit_hit_by_a_rate_limit_finishes_later_without_holding_the_search(conn, workspace_id, monkeypatch):
    """Live (Gemini free tier): one HTTP 429 put the provider in cooldown and the other ~130 unsure leads
    were silently skipped. Now the rest is picked up by a late job once the cooldown is over."""
    from leadforge.common.models import SourceRecord
    from leadforge.resolve.merge import upsert_business
    from leadforge.runner import searches

    gateway.reset()
    monkeypatch.setenv("LLM_MODE", "local")
    monkeypatch.setenv("LOCAL_LLM_URL", "http://ollama:11434/v1")
    params = {"keywords": ["embroidery shop"], "lat": 25.2, "lng": 55.27, "radius_km": 1, "country": "AE", "sources": ["osm"],
              "profile": {"id": 1, "name": "E", "offer": "Embroidery digitizing", "synonyms": [], "exclusions": [], "need_signals": []}}
    sid = conn.execute("INSERT INTO searches (workspace_id, type, status, params, created_at, updated_at) VALUES (%s,'leads','running',%s,now(),now()) RETURNING id",
                       (workspace_id, json.dumps(params))).fetchone()["id"]
    for i, name in enumerate(["Gulf Uniforms Trading", "Sharp Tailoring"]):
        bid, _ = upsert_business(conn, workspace_id, sid, SourceRecord(source="osm", source_id=f"node/{i}", name=name,
                                 categories=["clothes"], lat=25.2 + i * 0.001, lng=55.27, extra={}), "AE")
        searches.rescore(conn, bid, params)

    real_client = httpx.Client
    monkeypatch.setattr(gateway.httpx, "Client", lambda **kw: real_client(**{**kw, "transport": httpx.MockTransport(
        lambda r: httpx.Response(429, headers={"retry-after": "30"}))}))
    searches.maybe_finish(conn, sid)
    run_once(conn, "w1")  # ai.fit: rate limited

    late = conn.execute("SELECT search_id, payload, run_after > now() AS later FROM worker_jobs WHERE type='ai.fit' AND status='queued'").fetchone()
    assert late is not None and late["search_id"] is None and late["payload"]["search_id"] == sid and late["later"]
    run_once(conn, "w1")  # the search carries on: next post-stage
    assert conn.execute("SELECT count(*) AS n FROM worker_jobs WHERE search_id=%s AND type='resolve.fuzzy'", (sid,)).fetchone()["n"] == 1

    gateway.reset()  # cooldown over
    monkeypatch.setattr(gateway.httpx, "Client", lambda **kw: real_client(**{**kw, "transport": httpx.MockTransport(
        lambda r: chat('{"fit": 4, "reason": "makes uniforms"}'))}))
    conn.execute("UPDATE worker_jobs SET run_after = now(), priority = 0 WHERE type='ai.fit' AND status='queued'")
    run_once(conn, "w1")
    assert conn.execute("SELECT count(*) AS n FROM businesses WHERE ai_fit IS NOT NULL").fetchone()["n"] == 2
