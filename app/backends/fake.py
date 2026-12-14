"""In-memory backend, so the whole stack runs without a hypervisor."""

import itertools
import random
import threading
import time
from dataclasses import replace

from app.backends.base import VM, VMBackend
from app.errors import BackendTimeout, BackendUnreachable, VMNotFound, VMStateConflict


def default_vms() -> list[VM]:
    return [
        VM(
            vmid=vmid,
            name=f"sandbox-{vmid}",
            status="running" if vmid % 2 == 0 else "stopped",
            cpus=1 + vmid % 2,
            memory_mb=1024 * (1 + vmid % 3),
        )
        for vmid in range(100, 110)
    ]


class FakeBackend(VMBackend):
    def __init__(
        self,
        vms: list[VM] | None = None,
        latency_ms: int = 0,
        error_rate: float = 0.0,
        timeout_s: float = 5.0,
    ) -> None:
        self._vms = {vm.vmid: vm for vm in (vms if vms is not None else default_vms())}
        self._lock = threading.Lock()
        self._tasks = itertools.count(1)
        self.latency_ms = latency_ms
        self.error_rate = error_rate
        self.timeout_s = timeout_s

    def _simulate_call(self) -> None:
        if self.latency_ms / 1000 > self.timeout_s:
            time.sleep(self.timeout_s)
            raise BackendTimeout()
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        if self.error_rate and random.random() < self.error_rate:
            raise BackendUnreachable()

    def _find(self, vmid: int) -> VM:
        try:
            return self._vms[vmid]
        except KeyError:
            raise VMNotFound(f"no VM with id {vmid}") from None

    def list_vms(self) -> list[VM]:
        self._simulate_call()
        with self._lock:
            return sorted(self._vms.values(), key=lambda vm: vm.vmid)

    def get_vm(self, vmid: int) -> VM:
        self._simulate_call()
        with self._lock:
            return self._find(vmid)

    def _transition(self, vmid: int, target: str, task: str) -> str:
        self._simulate_call()
        # Check and change under one lock, so two concurrent starts cannot both succeed.
        with self._lock:
            vm = self._find(vmid)
            if vm.status == target:
                raise VMStateConflict(f"VM {vmid} is already {target}")
            self._vms[vmid] = replace(vm, status=target)
            return f"UPID:fake:{next(self._tasks):08X}:{task}:{vmid}:"

    def start(self, vmid: int) -> str:
        return self._transition(vmid, "running", "qmstart")

    def stop(self, vmid: int) -> str:
        return self._transition(vmid, "stopped", "qmstop")

    def ping(self) -> None:
        self._simulate_call()
