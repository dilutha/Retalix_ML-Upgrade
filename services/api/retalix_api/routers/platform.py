"""Dashboard, model intelligence, monitoring, notifications and administration endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from product_discontinuation.monitoring import PSI_MODERATE, PSI_SIGNIFICANT

from ..authentication.dependencies import Admin, Analyst, CurrentUser, UserDB
from ..core.errors import NotFoundError
from ..database.models import Profile, UserRole
from ..repositories import catalogue as catalogue_repo
from ..repositories import platform as repo
from ..schemas.common import Page, PageParams
from ..schemas.platform import (
    AuditLogOut,
    CalibrationOut,
    DashboardOut,
    DriftOut,
    ModelDetailOut,
    ModelMetricsOut,
    ModelVersionOut,
    MonitoringOverviewOut,
    MonitoringRunOut,
    NotificationOut,
    UserOut,
    UserUpdate,
)
from ..services.model_provider import provider

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
models_router = APIRouter(prefix="/models", tags=["models"])
monitoring_router = APIRouter(prefix="/monitoring", tags=["monitoring"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
admin_router = APIRouter(prefix="/admin", tags=["administration"])

UNLABELLED_NOTE = ("Edition 94 is the live catalogue: its outcomes are not known yet, so no accuracy, precision, "
                   "recall or calibration can be measured for it. Only input and prediction drift are monitored.")


@dashboard_router.get("/overview", response_model=DashboardOut, summary="Executive dashboard figures")
def overview(_: CurrentUser, db: UserDB, edition: int | None = None) -> dict:
    return catalogue_repo.dashboard(db, edition)


# ------------------------------------------------------------------ models
@models_router.get("", response_model=list[ModelVersionOut], summary="Registered model versions")
def list_models(_: CurrentUser, db: UserDB) -> list[dict]:
    return repo.list_models(db)


@models_router.get("/current", response_model=ModelDetailOut, summary="The production model and what is served")
def current_model(_: CurrentUser, db: UserDB) -> dict:
    model = repo.production_model(db)
    if model is None:
        raise NotFoundError("No model is in production.")
    detail = repo.model_detail(db, model)
    if provider.loaded:
        info = provider.get().info()
        detail["serving"] = {**info, "matches_registry": info["model_version"] == model.version
                             and info["feature_version"] == model.feature_version}
    return detail


@models_router.get("/{version}", response_model=ModelDetailOut, summary="Model version detail and lineage")
def get_model(version: str, _: CurrentUser, db: UserDB) -> dict:
    model = repo.get_model(db, version)
    if model is None:
        raise NotFoundError(f"Model version {version} was not found.")
    return repo.model_detail(db, model)


@models_router.get("/{version}/metrics", response_model=ModelMetricsOut, summary="All evaluation results")
def model_metrics(version: str, _: Analyst, db: UserDB) -> dict:
    model = repo.get_model(db, version)
    if model is None:
        raise NotFoundError(f"Model version {version} was not found.")
    return {"version": version, "evaluations": repo.evaluations(db, model.id)}


# ------------------------------------------------------------------ monitoring
def _alerts(run: dict | None) -> list[dict]:
    return list(run["alerts"]) if run else []


@monitoring_router.get("/overview", response_model=MonitoringOverviewOut, summary="Monitoring summary")
def monitoring_overview(_: Analyst, db: UserDB) -> dict:
    production = repo.production_model(db)
    model_id = production.id if production else None
    live = repo.latest_run(db, "live", model_id)
    backtest = repo.latest_run(db, "backtest", model_id)
    performance = repo.evaluations(db, model_id, ["cv_fold", "holdout_test"]) if model_id else []
    return {"production_model": production.version if production else None, "latest_live": live,
            "latest_backtest": backtest, "alerts": _alerts(live) + _alerts(backtest),
            "model_history": repo.model_history(db), "performance_by_edition": performance,
            "notes": [UNLABELLED_NOTE,
                      "Performance by edition comes from chronological validation (editions 90-92, models trained "
                      "only on earlier editions) and the held-out test edition 93.",
                      "Drift alerts trigger investigation, never automatic retraining."]}


@monitoring_router.get("/runs", response_model=list[MonitoringRunOut], summary="Monitoring run history")
def monitoring_runs(_: Analyst, db: UserDB, run_type: str | None = None,
                    limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict]:
    return repo.monitoring_runs(db, run_type, limit)


@monitoring_router.get("/drift", response_model=DriftOut, summary="Feature and prediction drift (PSI)")
def drift(_: Analyst, db: UserDB, run_id: uuid.UUID | None = None) -> dict:
    production = repo.production_model(db)
    run = repo.get_run(db, run_id) if run_id else repo.latest_run(db, "live", production.id if production else None)
    if run_id and run is None:
        raise NotFoundError("Monitoring run not found.")
    metrics = repo.drift_metrics(db, run["id"]) if run else []
    return {"run": run, "metrics": metrics,
            "thresholds": {"psi_moderate": PSI_MODERATE, "psi_significant": PSI_SIGNIFICANT}}


@monitoring_router.get("/calibration", response_model=CalibrationOut,
                       summary="Calibration quality (only where real outcomes exist)")
def calibration(_: Analyst, db: UserDB) -> dict:
    production = repo.production_model(db)
    if production is None:
        return {"model_version": None, "evaluations": [], "reliability": [], "backtest": None, "calibrator": None,
                "notes": ["No production model."]}
    evaluations = repo.evaluations(db, production.id, ["calibration"])
    backtest = repo.latest_run(db, "backtest", production.id)
    reliability = (backtest or {}).get("calibration", {}) or {}
    return {"model_version": production.version, "evaluations": evaluations,
            "reliability": reliability.get("reliability", []),
            "backtest": reliability or None, "calibrator": production.calibration_params,
            "notes": [UNLABELLED_NOTE,
                      "Calibrated probabilities use a Platt map fitted on out-of-fold predictions of editions 90-92. "
                      "Expected calibration error uses 10 quantile bins."]}


# ------------------------------------------------------------------ notifications
@notifications_router.get("", response_model=list[NotificationOut], summary="My notifications")
def list_notifications(user: CurrentUser, db: UserDB, unread_only: bool = False,
                       limit: Annotated[int, Query(ge=1, le=100)] = 30) -> list:
    return repo.notifications(db, user.user_id, unread_only, limit)


@notifications_router.post("/{notification_id}/read", summary="Mark a notification as read")
def read_notification(notification_id: int, user: CurrentUser, db: UserDB) -> dict:
    return {"updated": repo.mark_read(db, user.user_id, notification_id)}


@notifications_router.post("/read-all", summary="Mark all my notifications as read")
def read_all(user: CurrentUser, db: UserDB) -> dict:
    return {"updated": repo.mark_read(db, user.user_id, None)}


# ------------------------------------------------------------------ administration
@admin_router.get("/users", response_model=list[UserOut], summary="Users and roles")
def list_users(_: Admin, db: UserDB) -> list[dict]:
    return repo.users(db)


@admin_router.patch("/users/{user_id}", response_model=UserOut, summary="Change a user's role or status")
def update_user(user_id: uuid.UUID, body: UserUpdate, _: Admin, db: UserDB) -> dict:
    profile = db.get(Profile, user_id)
    if profile is None:
        raise NotFoundError("User not found.")
    if body.is_active is not None:
        profile.is_active = body.is_active
    if body.full_name is not None:
        profile.full_name = body.full_name
    if body.role is not None:
        role = db.get(UserRole, user_id)
        if role is None:
            db.add(UserRole(user_id=user_id, role=body.role))
        else:
            role.role = body.role
    db.flush()
    db.expire_all()
    return next(u for u in repo.users(db) if u["id"] == user_id)


class AuditQuery(PageParams):
    entity_type: str | None = None


@admin_router.get("/audit-logs", response_model=Page[AuditLogOut], summary="Audit trail")
def audit_logs(_: Admin, db: UserDB, q: Annotated[AuditQuery, Query()]) -> dict:
    items, total = repo.audit_logs(db, q.entity_type, q.offset, q.page_size)
    return {"items": items, "total": total, "page": q.page, "page_size": q.page_size}
