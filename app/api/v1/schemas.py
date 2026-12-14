from datetime import datetime

from pydantic import BaseModel


class VMOut(BaseModel):
    vmid: int
    name: str
    status: str
    cpus: int
    memory_mb: int


class VMList(BaseModel):
    vms: list[VMOut]


class OperationAccepted(BaseModel):
    operation_id: int
    vmid: int
    action: str
    task_id: str


class OperationOut(BaseModel):
    id: int
    vmid: int
    action: str
    requested_by: str
    requested_at: datetime
    status: str
    proxmox_upid: str | None
    duration_ms: int | None
    error: str | None


class OperationList(BaseModel):
    operations: list[OperationOut]
