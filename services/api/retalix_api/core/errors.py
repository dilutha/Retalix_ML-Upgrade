"""Application errors and handlers. Responses never include stack traces, SQL or secrets."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .logging import request_id_var

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class NotFoundError(AppError):
    status_code, code = status.HTTP_404_NOT_FOUND, "not_found"


class ForbiddenError(AppError):
    status_code, code = status.HTTP_403_FORBIDDEN, "forbidden"


class UnauthorizedError(AppError):
    status_code, code = status.HTTP_401_UNAUTHORIZED, "unauthorized"


class ConflictError(AppError):
    status_code, code = status.HTTP_409_CONFLICT, "conflict"


class UnprocessableError(AppError):
    status_code, code = status.HTTP_422_UNPROCESSABLE_ENTITY, "unprocessable"


class ServiceUnavailableError(AppError):
    status_code, code = status.HTTP_503_SERVICE_UNAVAILABLE, "service_unavailable"


def _body(code: str, message: str, details=None) -> dict:
    error = {"code": code, "message": message, "request_id": request_id_var.get()}
    if details:
        error["details"] = details
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status_code, headers=headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse(_body("http_error", str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        details = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(_body("validation_error", "The request is invalid.", details), status_code=422)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError):
        logger.warning("integrity error", extra={"pgcode": getattr(exc.orig, "sqlstate", None)})
        return JSONResponse(_body("conflict", "The change conflicts with existing data or a data rule."),
                            status_code=409)

    @app.exception_handler(DBAPIError)
    async def db_error(_: Request, exc: DBAPIError):
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate == "42501":  # insufficient_privilege: RLS or a guard trigger refused the operation
            return JSONResponse(_body("forbidden", "You do not have permission to perform this action."),
                                status_code=403)
        if sqlstate == "23514":  # check_violation raised by a data-integrity trigger
            return JSONResponse(_body("conflict", "The change violates a data rule."), status_code=409)
        logger.exception("database error", extra={"pgcode": sqlstate})
        return JSONResponse(_body("database_error", "A database error occurred."), status_code=500)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        logger.exception("unhandled error")
        return JSONResponse(_body("internal_error", "An unexpected error occurred."), status_code=500)
