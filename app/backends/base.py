"""The interface every VM backend implements."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class VM:
    vmid: int
    name: str
    status: str
    cpus: int
    memory_mb: int


class VMBackend(ABC):
    @abstractmethod
    def list_vms(self) -> list[VM]: ...

    @abstractmethod
    def get_vm(self, vmid: int) -> VM:
        """Raise VMNotFound if there is no such VM."""

    @abstractmethod
    def start(self, vmid: int) -> str:
        """Ask for the VM to start and return the task ID. Raise VMStateConflict if running."""

    @abstractmethod
    def stop(self, vmid: int) -> str:
        """Ask for the VM to stop and return the task ID. Raise VMStateConflict if stopped."""

    @abstractmethod
    def ping(self) -> None:
        """Raise if the backend cannot be reached."""
