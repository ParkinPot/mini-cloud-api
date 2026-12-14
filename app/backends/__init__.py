from app.backends.base import VM, VMBackend
from app.backends.fake import FakeBackend
from app.backends.proxmox import ProxmoxBackend, connect
from app.config import Settings


def build_backend(settings: Settings) -> VMBackend:
    if settings.backend == "proxmox":
        return ProxmoxBackend(connect(settings), settings.proxmox_node)
    return FakeBackend(
        latency_ms=settings.fake_latency_ms,
        error_rate=settings.fake_error_rate,
        timeout_s=settings.backend_timeout_s,
    )


__all__ = ["VM", "FakeBackend", "ProxmoxBackend", "VMBackend", "build_backend"]
