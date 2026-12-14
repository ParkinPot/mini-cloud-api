"""Errors the API returns. Every error uses the same JSON body."""


class APIError(Exception):
    status = 500
    code = "internal_error"
    message = "internal error"

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)
        if message:
            self.message = message


class Unauthorized(APIError):
    status, code, message = 401, "unauthorized", "missing or invalid API key"


class VMNotFound(APIError):
    status, code, message = 404, "vm_not_found", "no such VM"


class VMStateConflict(APIError):
    status, code, message = 409, "vm_state_conflict", "VM is already in that state"


class BackendUnreachable(APIError):
    status, code, message = 502, "backend_unreachable", "the hypervisor could not be reached"


class BackendTimeout(APIError):
    status, code, message = 504, "backend_timeout", "the hypervisor did not answer in time"


class DatabaseUnavailable(APIError):
    status, code, message = 503, "database_unavailable", "the audit database is unavailable"


def error_body(code: str, message: str, request_id: str) -> dict:
    return {"error": {"code": code, "message": message, "request_id": request_id}}
