import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.backends import FakeBackend
from app.config import Settings
from app.errors import DatabaseUnavailable
from app.main import create_app

API_KEY = "test-key"


class MemoryRepo:
    """Stands in for AuditRepo in unit tests."""

    def __init__(self):
        self.rows: list[dict] = []
        self.down = False

    def _check(self):
        if self.down:
            raise DatabaseUnavailable()

    def create(self, vmid, action, requested_by):
        self._check()
        self.rows.append(
            {
                "id": len(self.rows) + 1,
                "vmid": vmid,
                "action": action,
                "requested_by": requested_by,
                "requested_at": dt.datetime.now(dt.UTC),
                "status": "pending",
                "proxmox_upid": None,
                "duration_ms": None,
                "error": None,
            }
        )
        return len(self.rows)

    def finish(self, operation_id, status, upid, duration_ms, error):
        self._check()
        self.rows[operation_id - 1].update(
            status=status, proxmox_upid=upid, duration_ms=duration_ms, error=error
        )

    def list(self, vmid, limit):
        self._check()
        rows = [r for r in reversed(self.rows) if vmid is None or r["vmid"] == vmid]
        return rows[:limit]

    def ping(self):
        self._check()


@pytest.fixture
def settings():
    return Settings(api_key=API_KEY, database_url="postgresql://unused")


@pytest.fixture
def repo():
    return MemoryRepo()


@pytest.fixture
def backend():
    return FakeBackend()


@pytest.fixture
def client(settings, backend, repo):
    with TestClient(create_app(settings, backend, repo)) as test_client:
        test_client.headers["X-API-Key"] = API_KEY
        yield test_client
