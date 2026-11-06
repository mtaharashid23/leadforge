"""Tests run against leadforge_test, migrated by Laravel (`php artisan migrate --env=testing`)."""

import json
import os

import psycopg
import pytest
from psycopg.rows import dict_row

DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://leadforge:leadforge_dev@127.0.0.1:5433/leadforge_test")


def connect() -> psycopg.Connection:
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


@pytest.fixture
def conn():
    c = connect()
    c.execute("TRUNCATE worker_jobs, searches, memberships, workspaces, source_records RESTART IDENTITY CASCADE")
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
