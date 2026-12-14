"""Run against a real PostgreSQL given by TEST_DATABASE_URL. The table is truncated."""

import os

import pytest
from fastapi.testclient import TestClient

from app.backends import FakeBackend
from app.config import Settings
from app.db.audit_repo import AuditRepo
from app.db.pool import apply_migrations, create_pool
from app.main import create_app

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")
HEADERS = {"X-API-Key": "test-key"}


@pytest.fixture
def pool():
    pool = create_pool(URL, 4)
    apply_migrations(pool)
    with pool.connection() as conn:
        conn.execute("TRUNCATE operations RESTART IDENTITY")
    yield pool
    pool.close()


@pytest.fixture
def client():
    settings = Settings(api_key="test-key", database_url=URL)
    with TestClient(create_app(settings, FakeBackend()), headers=HEADERS) as test_client:
        yield test_client


def test_migration_can_be_applied_twice(pool):
    apply_migrations(pool)
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'operations'"
        ).fetchall()
    assert "operations_vmid_requested_at_idx" in {row["indexname"] for row in rows}


def test_success_and_failure_are_both_recorded(pool, client):
    assert client.post("/api/v1/vms/101/start").status_code == 202
    assert client.post("/api/v1/vms/101/start").status_code == 409

    newest, oldest = client.get("/api/v1/operations?vmid=101").json()["operations"]

    assert (oldest["status"], oldest["error"]) == ("accepted", None)
    assert oldest["proxmox_upid"].startswith("UPID:")
    assert oldest["duration_ms"] >= 0
    assert (newest["status"], newest["error"]) == ("failed", "vm_state_conflict")


def test_filter_and_limit(pool):
    repo = AuditRepo(pool)
    for vmid in (100, 101, 100):
        repo.create(vmid, "stop", "key:test")
    assert [row["id"] for row in repo.list(100, 10)] == [3, 1]
    assert [row["id"] for row in repo.list(None, 2)] == [3, 2]


def test_sql_input_is_data_not_code(pool):
    repo = AuditRepo(pool)
    hostile = "x'); DROP TABLE operations; --"
    repo.create(100, "start", hostile)
    assert repo.list(None, 1)[0]["requested_by"] == hostile


def test_database_down_means_not_ready_and_no_action():
    backend = FakeBackend()
    dead = create_pool("postgresql://nobody:x@127.0.0.1:1/none", 1)
    settings = Settings(api_key="test-key", database_url=URL)
    client = TestClient(create_app(settings, backend, AuditRepo(dead)), headers=HEADERS)
    try:
        assert client.get("/readyz").status_code == 503
        assert client.post("/api/v1/vms/101/start").status_code == 503
        assert backend.get_vm(101).status == "stopped"
    finally:
        dead.close()
