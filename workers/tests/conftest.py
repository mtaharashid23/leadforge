"""Tests run against leadforge_test (never the dev DB). Migrate it with `php artisan migrate --env=testing`
(`.env.testing` points only at leadforge_test). Never run migrate:fresh without checking the target DB."""

import json
import os

import psycopg
import pytest
from psycopg.rows import dict_row

DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://leadforge:leadforge_dev@127.0.0.1:5433/leadforge_test")


def connect() -> psycopg.Connection:
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


@pytest.fixture(autouse=True)
def _isolated_overpass(monkeypatch):
    """Tests talk to mocked endpoints only: no own-server URL from the container env, no cooldowns
    left over from another test."""
    from leadforge.connectors.osm import overpass

    monkeypatch.delenv("OVERPASS_URL", raising=False)
    monkeypatch.delenv("OVERPASS_PUBLIC", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)  # never download real datasets from tests
    for var in ("LLM_MODE", "LLM_PROVIDERS", "GROQ_API_KEY", "GEMINI_API_KEY", "LOCAL_LLM_URL"):
        monkeypatch.delenv(var, raising=False)  # never call a real AI provider from tests
    from leadforge.llm import gateway
    gateway.reset()
    overpass.reset_cooldowns()
    yield
    overpass.reset_cooldowns()


@pytest.fixture(autouse=True)
def _no_rdap_network(monkeypatch):
    """enrich.site looks up domain registration dates; tests must never reach rdap.org."""
    import httpx

    from leadforge.enrich import rdap
    monkeypatch.setattr(rdap, "DEFAULT_TRANSPORT", httpx.MockTransport(lambda request: httpx.Response(404)))


@pytest.fixture(autouse=True)
def _no_registry_key(monkeypatch):
    """Company registries stay off in tests unless a test sets a key; they never reach the real API."""
    import httpx

    from leadforge.connectors.registry import companies_house
    monkeypatch.delenv("COMPANIES_HOUSE_API_KEY", raising=False)
    monkeypatch.setattr(companies_house, "MIN_INTERVAL", 0)
    monkeypatch.setattr(companies_house, "DEFAULT_TRANSPORT", httpx.MockTransport(lambda request: httpx.Response(404)))


@pytest.fixture
def conn():
    c = connect()
    c.execute("TRUNCATE worker_jobs, searches, memberships, workspaces, source_records, domain_email_profiles, overpass_cache, llm_cache, domain_registrations RESTART IDENTITY CASCADE")
    yield c
    c.close()


@pytest.fixture
def workspace_id(conn) -> int:
    return conn.execute("INSERT INTO workspaces (name, created_at, updated_at) VALUES ('t', now(), now()) RETURNING id").fetchone()["id"]


@pytest.fixture
def make_job(conn, workspace_id):
    def _make(job_type: str = "demo.count", payload: dict | None = None, *, with_search: bool = True, max_attempts: int = 5) -> dict:
        search_id = None
        if with_search:
            search_id = conn.execute(
                "INSERT INTO searches (workspace_id, type, created_at, updated_at) VALUES (%s, 'demo', now(), now()) RETURNING id",
                (workspace_id,),
            ).fetchone()["id"]
        body = {"search_id": search_id, "steps": 3, "step_seconds": 0} if payload is None else {"search_id": search_id, **payload}
        return conn.execute(
            """INSERT INTO worker_jobs (workspace_id, search_id, type, payload, max_attempts, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, now(), now()) RETURNING *""",
            (workspace_id, search_id, job_type, json.dumps(body), max_attempts),
        ).fetchone()

    return _make
