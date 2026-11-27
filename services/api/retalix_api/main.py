"""FastAPI application factory.

Run locally:  uvicorn retalix_api.main:app --reload --port 8000
OpenAPI:      /docs (Swagger UI), /redoc, /openapi.json
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from . import __version__
from .core.config import Settings, get_settings
from .core.errors import install_error_handlers
from .core.logging import configure_logging
from .database.models import ModelVersion
from .database.session import service_session
from .middleware.request_context import RequestContextMiddleware
from .routers import auth, catalogue, health, predictions, reviews
from .routers.platform import admin_router, dashboard_router, models_router, monitoring_router, notifications_router
from .schemas.common import ErrorResponse
from .services.model_provider import provider

logger = logging.getLogger(__name__)


def _registered_feature_version(settings: Settings) -> str | None:
    """Feature contract recorded for the production model, if the database is reachable."""
    try:
        with service_session() as session:
            return session.scalar(select(ModelVersion.feature_version).where(ModelVersion.stage == "production"))
    except Exception as err:
        logger.warning("could not read the registered feature version", extra={"error": type(err).__name__})
        return None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.load_model_on_startup and not provider.loaded:
            provider.load(settings, expected_feature_version=_registered_feature_version(settings))
        yield

    app = FastAPI(
        title=settings.api_title, version=__version__, lifespan=lifespan,
        description=("REST API of Retalix Intelligence. All predictions, calibrated probabilities, risk bands, SHAP "
                     "explanations and what-if results are computed by the Python inference service around the "
                     "validated product_discontinuation package. Authenticate with a Supabase access token "
                     "(`Authorization: Bearer <token>`)."),
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url="/redoc" if settings.environment != "production" else None,
    )
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type",
                                                                                  "X-Request-Id"])
    app.include_router(health.router)
    api = APIRouter(prefix="/api/v1")
    for router in (auth.router, catalogue.router, predictions.router, reviews.router, dashboard_router,
                   models_router, monitoring_router, notifications_router, admin_router):
        api.include_router(router)
    app.include_router(api)
    return app


app = create_app()
