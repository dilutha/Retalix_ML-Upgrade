from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .. import __version__
from ..database.session import check_database
from ..services.model_provider import provider

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health", summary="Liveness probe")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/ready", summary="Readiness probe: database reachable and model loaded")
def ready() -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        checks["database"] = "ok" if check_database() else "failed"
    except Exception as err:
        logger.warning("readiness database check failed", extra={"error": type(err).__name__})
        checks["database"] = "failed"
    checks["model"] = "ok" if provider.loaded else "not loaded"
    body: dict = {"status": "ready" if all(v == "ok" for v in checks.values()) else "not ready", "checks": checks}
    if provider.loaded:
        body["model_version"] = provider.get().model_version
    return JSONResponse(body, status_code=200 if body["status"] == "ready" else 503)
