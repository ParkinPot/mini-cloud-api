"""Application factory. Run with: uvicorn app.main:create_app --factory"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import logging as app_logging
from app.api.v1 import health, operations, vms
from app.auth import digest
from app.backends import VMBackend, build_backend
from app.config import Settings
from app.db.audit_repo import AuditRepo
from app.db.pool import apply_migrations, create_pool
from app.errors import APIError, error_body
from app.logging import request_id_var
from app.metrics import Metrics
from app.middleware import RequestMiddleware
from app.service import VMService

log = logging.getLogger("minicloud")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(error_body(code, message, request_id_var.get()), status_code=status)


def create_app(
    settings: Settings | None = None,
    backend: VMBackend | None = None,
    repo: AuditRepo | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own backend or audit repo."""
    settings = settings or Settings.from_env()
    app_logging.configure(settings.log_level)
    metrics = Metrics()
    pool = create_pool(settings.database_url, settings.db_pool_size) if repo is None else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if pool is not None:
            apply_migrations(pool)
        log.info("started with %s backend", settings.backend)
        yield
        if pool is not None:
            pool.close()

    app = FastAPI(title="Mini Cloud API", version="2.0.0", lifespan=lifespan)
    app.state.key_digest = digest(settings.api_key)
    app.state.metrics = metrics
    app.state.service = VMService(
        backend or build_backend(settings), repo or AuditRepo(pool), metrics
    )

    @app.exception_handler(APIError)
    def api_error(request: Request, exc: APIError):
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, exc: RequestValidationError):
        fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in exc.errors())
        return _error(422, "invalid_request", f"invalid value for {fields}")

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException):
        return _error(exc.status_code, "http_error", str(exc.detail))

    app.add_middleware(RequestMiddleware, metrics=metrics)
    app.include_router(vms.router)
    app.include_router(operations.router)
    app.include_router(health.router)
    return app
