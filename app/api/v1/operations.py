from fastapi import APIRouter, Depends, Query, Request

from app.api.v1.schemas import OperationList
from app.auth import require_api_key

router = APIRouter(prefix="/api/v1/operations", tags=["operations"])


@router.get("", response_model=OperationList)
def list_operations(
    request: Request,
    vmid: int | None = Query(None, ge=1, le=999_999_999),
    limit: int = Query(50, ge=1, le=500),
    caller: str = Depends(require_api_key),
):
    return {"operations": request.app.state.service.repo.list(vmid, limit)}
