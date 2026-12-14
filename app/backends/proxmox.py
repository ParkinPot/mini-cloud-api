"""Backend that drives a Proxmox VE node through its HTTPS API with an API token."""

from collections.abc import Callable
from typing import Any

import requests
from proxmoxer import ProxmoxAPI, ResourceException

from app.backends.base import VM, VMBackend
from app.config import Settings
from app.errors import BackendTimeout, BackendUnreachable, VMNotFound, VMStateConflict


def connect(settings: Settings) -> ProxmoxAPI:
    verify: bool | str = settings.proxmox_verify_tls
    if verify and settings.proxmox_ca_bundle:
        verify = settings.proxmox_ca_bundle
    return ProxmoxAPI(
        settings.proxmox_host,
        port=settings.proxmox_port,
        user=settings.proxmox_user,
        token_name=settings.proxmox_token_name,
        token_value=settings.proxmox_token_secret,
        verify_ssl=verify,
        timeout=settings.backend_timeout_s,
    )


class ProxmoxBackend(VMBackend):
    def __init__(self, client: Any, node: str) -> None:
        self._client = client
        self._node = node

    def _call(self, request: Callable[[], Any]) -> Any:
        """Run one Proxmox request and translate its failures into API errors."""
        try:
            return request()
        except requests.exceptions.ConnectTimeout as exc:
            raise BackendUnreachable() from exc
        except requests.exceptions.Timeout as exc:
            raise BackendTimeout() from exc
        except (requests.exceptions.RequestException, ResourceException) as exc:
            raise BackendUnreachable() from exc

    @staticmethod
    def _to_vm(raw: dict) -> VM:
        return VM(
            vmid=int(raw["vmid"]),
            name=raw.get("name", ""),
            status=raw.get("status", "unknown"),
            cpus=int(raw.get("cpus", 0)),
            memory_mb=int(raw.get("maxmem", 0)) // (1024 * 1024),
        )

    def list_vms(self) -> list[VM]:
        raw = self._call(lambda: self._client.nodes(self._node).qemu.get())
        return sorted((self._to_vm(item) for item in raw), key=lambda vm: vm.vmid)

    def get_vm(self, vmid: int) -> VM:
        # Proxmox answers 500 for an unknown ID, so look it up in the list instead.
        for vm in self.list_vms():
            if vm.vmid == vmid:
                return vm
        raise VMNotFound(f"no VM with id {vmid}")

    def start(self, vmid: int) -> str:
        if self.get_vm(vmid).status == "running":
            raise VMStateConflict(f"VM {vmid} is already running")
        return self._call(lambda: self._client.nodes(self._node).qemu(vmid).status.start.post())

    def stop(self, vmid: int) -> str:
        if self.get_vm(vmid).status == "stopped":
            raise VMStateConflict(f"VM {vmid} is already stopped")
        return self._call(lambda: self._client.nodes(self._node).qemu(vmid).status.stop.post())

    def ping(self) -> None:
        self._call(lambda: self._client.version.get())
