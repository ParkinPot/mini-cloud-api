from dataclasses import asdict

from fastapi import APIRouter, Depends, Path, Request

from app.api.v1.schemas import OperationAccepted, VMList, VMOut
from app.auth import require_api_key

router = APIRouter(prefix="/api/v1/vms", tags=["vms"])

VMID = Path(ge=1, le=999_999_999)


@router.get("", response_model=VMList)
def list_vms(request: Request, caller: str = Depends(require_api_key)):
    return {"vms": [asdict(vm) for vm in request.app.state.service.list_vms()]}


@router.get("/{vmid}", response_model=VMOut)
def get_vm(request: Request, vmid: int = VMID, caller: str = Depends(require_api_key)):
    return asdict(request.app.state.service.get_vm(vmid))


def _operate(request: Request, vmid: int, action: str, caller: str) -> dict:
    operation_id, task_id = request.app.state.service.operate(vmid, action, caller)
    return {"operation_id": operation_id, "vmid": vmid, "action": action, "task_id": task_id}


@router.post("/{vmid}/start", status_code=202, response_model=OperationAccepted)
def start_vm(request: Request, vmid: int = VMID, caller: str = Depends(require_api_key)):
    return _operate(request, vmid, "start", caller)


@router.post("/{vmid}/stop", status_code=202, response_model=OperationAccepted)
def stop_vm(request: Request, vmid: int = VMID, caller: str = Depends(require_api_key)):
    return _operate(request, vmid, "stop", caller)
