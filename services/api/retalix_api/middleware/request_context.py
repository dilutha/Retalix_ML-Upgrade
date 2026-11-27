"""Request id propagation, access logging and security headers."""
from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from ..core.logging import request_id_var, user_id_var

logger = logging.getLogger("retalix_api.access")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        user_token = user_id_var.set(None)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = request_id
            response.headers.setdefault("x-content-type-options", "nosniff")
            response.headers.setdefault("x-frame-options", "DENY")
            response.headers.setdefault("referrer-policy", "no-referrer")
            response.headers.setdefault("cache-control", "no-store")
            return response
        finally:
            if request.url.path not in ("/health", "/ready"):
                logger.info("request", extra={"method": request.method, "path": request.url.path, "status": status,
                                              "duration_ms": round((time.perf_counter() - start) * 1000, 1)})
            request_id_var.reset(token)
            user_id_var.reset(user_token)
