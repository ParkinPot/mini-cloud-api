"""Manual check against a real node, using a disposable VM. Never runs in CI.

MINICLOUD_BACKEND=proxmox PROXMOX_TEST_VMID=999 pytest -m proxmox
"""

import os
import time

import pytest

from app.backends import build_backend
from app.config import Settings

pytestmark = [
    pytest.mark.proxmox,
    pytest.mark.skipif(not os.environ.get("PROXMOX_TEST_VMID"), reason="no test VM given"),
]


def wait_for(backend, vmid, status):
    for _ in range(60):
        if backend.get_vm(vmid).status == status:
            return
        time.sleep(1)
    pytest.fail(f"VM {vmid} never became {status}")


def test_start_and_stop_a_real_vm():
    backend = build_backend(Settings.from_env())
    vmid = int(os.environ["PROXMOX_TEST_VMID"])
    assert backend.get_vm(vmid).status == "stopped", "start from a stopped VM"

    assert backend.start(vmid).startswith("UPID:")
    wait_for(backend, vmid, "running")
    assert backend.stop(vmid).startswith("UPID:")
    wait_for(backend, vmid, "stopped")
