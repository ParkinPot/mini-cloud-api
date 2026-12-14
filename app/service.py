"""Business logic between the routes and the backend and audit log."""

import logging
import time
from collections.abc import Callable
from contextlib import contextmanager

from app.backends.base import VM, VMBackend
from app.db.audit_repo import AuditRepo
from app.errors import APIError
from app.metrics import Metrics

log = logging.getLogger("minicloud.service")


class VMService:
    def __init__(self, backend: VMBackend, repo: AuditRepo, metrics: Metrics) -> None:
        self.backend = backend
        self.repo = repo
        self.metrics = metrics

    @contextmanager
    def _timed(self, operation: str):
        started = time.perf_counter()
        outcome = "error"
        try:
            yield
            outcome = "ok"
        finally:
            self.metrics.backend_latency.labels(operation, outcome).observe(
                time.perf_counter() - started
            )

    def list_vms(self) -> list[VM]:
        with self._timed("list"):
            return self.backend.list_vms()

    def get_vm(self, vmid: int) -> VM:
        with self._timed("get"):
            return self.backend.get_vm(vmid)

    def operate(self, vmid: int, action: str, requested_by: str) -> tuple[int, str]:
        """Start or stop a VM, recording the attempt whether or not it works."""
        call: Callable[[int], str] = self.backend.start if action == "start" else self.backend.stop
        # Written first: if the database is down, nothing happens to the VM unrecorded.
        operation_id = self.repo.create(vmid, action, requested_by)
        started = time.perf_counter()
        upid, error = None, "internal_error"
        try:
            with self._timed(action):
                upid = call(vmid)
            error = None
        except APIError as exc:
            error = exc.code
            raise
        finally:
            status = "failed" if error else "accepted"
            self.metrics.vm_operations.labels(action, error or status).inc()
            self._record(operation_id, status, upid, started, error)
            log.info(
                "vm operation %s",
                status,
                extra={"vmid": vmid, "action": action, "operation_id": operation_id},
            )
        return operation_id, upid

    def _record(
        self, operation_id: int, status: str, upid: str | None, started: float, error: str | None
    ) -> None:
        duration_ms = round((time.perf_counter() - started) * 1000)
        try:
            self.repo.finish(operation_id, status, upid, duration_ms, error)
        except APIError:
            # The VM call already happened; report its result and leave the row 'pending'.
            log.error("could not update audit row", extra={"operation_id": operation_id})
