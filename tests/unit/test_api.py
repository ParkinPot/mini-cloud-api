import json
import logging

import pytest

from app.errors import DatabaseUnavailable
from app.logging import JsonFormatter


def test_list_vms(client):
    vms = client.get("/api/v1/vms").json()["vms"]
    assert [vm["vmid"] for vm in vms] == list(range(100, 110))
    assert set(vms[0]) == {"vmid", "name", "status", "cpus", "memory_mb"}


def test_get_vm(client):
    assert client.get("/api/v1/vms/100").json()["status"] == "running"


@pytest.mark.parametrize(
    ("vmid", "action", "after"), [(101, "start", "running"), (100, "stop", "stopped")]
)
def test_start_and_stop_change_state_and_are_recorded(client, repo, vmid, action, after):
    response = client.post(f"/api/v1/vms/{vmid}/{action}")

    assert response.status_code == 202
    assert response.json()["task_id"].startswith("UPID:fake:")
    assert client.get(f"/api/v1/vms/{vmid}").json()["status"] == after
    [row] = repo.rows
    assert (row["vmid"], row["action"], row["status"], row["error"]) == (
        vmid,
        action,
        "accepted",
        None,
    )
    assert row["requested_by"].startswith("key:")
    assert "test-key" not in row["requested_by"]


@pytest.mark.parametrize(("vmid", "action"), [(100, "start"), (101, "stop")])
def test_wrong_state_is_a_conflict_and_is_recorded(client, repo, vmid, action):
    response = client.post(f"/api/v1/vms/{vmid}/{action}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "vm_state_conflict"
    assert (repo.rows[0]["status"], repo.rows[0]["error"]) == ("failed", "vm_state_conflict")


@pytest.mark.parametrize(
    ("method", "path"), [("get", "/api/v1/vms/999"), ("post", "/api/v1/vms/999/start")]
)
def test_unknown_vm(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "vm_not_found"


@pytest.mark.parametrize("headers", [{"X-API-Key": ""}, {"X-API-Key": "wrong"}])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/vms"),
        ("get", "/api/v1/vms/100"),
        ("post", "/api/v1/vms/101/start"),
        ("post", "/api/v1/vms/100/stop"),
        ("get", "/api/v1/operations"),
    ],
)
def test_every_api_route_requires_the_key(client, repo, headers, method, path):
    response = getattr(client, method)(path, headers=headers)
    assert response.status_code == 401
    assert repo.rows == []


@pytest.mark.parametrize(
    ("latency_ms", "error_rate", "status", "code"),
    [(50, 0.0, 504, "backend_timeout"), (0, 1.0, 502, "backend_unreachable")],
)
def test_backend_failures(client, backend, repo, latency_ms, error_rate, status, code):
    backend.latency_ms, backend.error_rate, backend.timeout_s = latency_ms, error_rate, 0.01

    response = client.post("/api/v1/vms/101/start")

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert repo.rows[0]["error"] == code


def test_database_down_leaves_the_vm_untouched(client, backend, repo):
    repo.down = True

    response = client.post("/api/v1/vms/101/start")

    assert response.status_code == 503
    assert backend.get_vm(101).status == "stopped"


def test_failed_audit_update_still_reports_the_vm_result(client, repo, monkeypatch):
    def lost(*args):
        raise DatabaseUnavailable()

    monkeypatch.setattr(repo, "finish", lost)

    assert client.post("/api/v1/vms/101/start").status_code == 202
    assert repo.rows[0]["status"] == "pending"


def test_unexpected_error_hides_details(client, backend, repo, monkeypatch):
    def boom(vmid):
        raise ValueError("secret internal detail")

    monkeypatch.setattr(backend, "start", boom)

    response = client.post("/api/v1/vms/101/start")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in response.text
    assert repo.rows[0]["status"] == "failed"


def test_operations_filter_and_limit(client):
    client.post("/api/v1/vms/101/start")
    client.post("/api/v1/vms/103/start")
    client.post("/api/v1/vms/101/stop")

    one_vm = client.get("/api/v1/operations", params={"vmid": 101}).json()["operations"]
    assert [op["action"] for op in one_vm] == ["stop", "start"]
    assert len(client.get("/api/v1/operations?limit=2").json()["operations"]) == 2


@pytest.mark.parametrize("path", ["/api/v1/operations?limit=0", "/api/v1/vms/abc"])
def test_invalid_input_uses_the_common_error_body(client, path):
    response = client.get(path)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_unknown_route_uses_the_common_error_body(client):
    assert client.get("/nope").json()["error"]["code"] == "http_error"


def test_health_and_readiness(client, repo):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").json()["checks"] == {"database": "ok", "backend": "ok"}

    repo.down = True
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "unavailable"
    assert client.get("/healthz").status_code == 200


def test_metrics_use_route_templates(client):
    client.get("/api/v1/vms/100")
    client.post("/api/v1/vms/101/start")
    client.get("/random-scan-path")

    text = client.get("/metrics").text

    assert 'route="/api/v1/vms/{vmid}",status="200"' in text
    assert 'route="unmatched",status="404"' in text
    assert "random-scan-path" not in text
    assert 'minicloud_vm_operations_total{action="start",result="accepted"} 1.0' in text
    assert "minicloud_backend_call_duration_seconds_bucket" in text


def test_request_id_is_echoed_or_replaced(client):
    def echoed(value):
        return client.get("/healthz", headers={"X-Request-ID": value}).headers["x-request-id"]

    assert echoed("abc-1") == "abc-1"
    replaced = echoed("bad id!")
    assert replaced != "bad id!" and len(replaced) == 32


def test_logs_are_json_with_the_request_id(client):
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(json.loads(JsonFormatter().format(record)))

    handler = Capture()
    logging.getLogger("minicloud").addHandler(handler)
    try:
        client.post("/api/v1/vms/101/start", headers={"X-Request-ID": "trace-me"})
    finally:
        logging.getLogger("minicloud").removeHandler(handler)

    assert {r["request_id"] for r in records} == {"trace-me"}
    assert any(r["message"] == "request" and r["status"] == 202 for r in records)
