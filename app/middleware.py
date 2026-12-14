"""Request ID, access log, request metrics and the last-resort error handler.

Written as plain ASGI middleware, which adds less overhead than BaseHTTPMiddleware.
"""

import logging
import re
import time
import uuid

from fastapi.responses import JSONResponse

from app.errors import error_body
from app.logging import request_id_var
from app.metrics import Metrics

log = logging.getLogger("minicloud.request")
# A caller's ID is echoed into logs and headers, so accept only a harmless shape.
SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
QUIET_PATHS = {"/healthz", "/metrics"}


class RequestMiddleware:
    def __init__(self, app, metrics: Metrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = dict(scope["headers"])
        supplied = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = supplied if SAFE_ID.fullmatch(supplied) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-request-id", request_id.encode()),
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            log.exception("unhandled error")
            if response_started:
                raise
            body = error_body("internal_error", "internal error", request_id)
            await JSONResponse(body, status_code=500)(scope, receive, send_with_id)
        finally:
            elapsed = time.perf_counter() - started
            path = scope["path"]
            if path not in QUIET_PATHS:
                # The route template, not the raw path, keeps label cardinality bounded.
                route = getattr(scope.get("route"), "path", "unmatched")
                labels = (scope["method"], route, str(status))
                self.metrics.requests.labels(*labels).inc()
                self.metrics.latency.labels(*labels).observe(elapsed)
                log.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": path,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 2),
                    },
                )
            request_id_var.reset(token)
