"""Unauthenticated endpoints for the container healthcheck, probes and Prometheus."""

import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter()
log = logging.getLogger("minicloud.health")


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request):
    service = request.app.state.service
    checks = {}
    for name, ping in (("database", service.repo.ping), ("backend", service.backend.ping)):
        try:
            ping()
            checks[name] = "ok"
        except Exception:
            log.warning("readiness check failed: %s", name, exc_info=True)
            checks[name] = "unavailable"
    ready = all(value == "ok" for value in checks.values())
    body = {"status": "ready" if ready else "not_ready", "checks": checks}
    return JSONResponse(body, status_code=200 if ready else 503)


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    data = generate_latest(request.app.state.metrics.registry)
    return Response(data, media_type=CONTENT_TYPE_LATEST)
