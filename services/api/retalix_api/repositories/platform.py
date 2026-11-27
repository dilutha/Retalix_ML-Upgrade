"""Model registry, monitoring, notification and administration queries."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..database.models import (
    AuditLog,
    DriftMetric,
    ModelEvaluation,
    ModelMonitoringRun,
    ModelVersion,
    Notification,
    Profile,
    UserRole,
    as_dict,
)

HEADLINE = {("holdout_test", "roc_auc"): "test_roc_auc", ("holdout_test", "pr_auc"): "test_pr_auc",
            ("chronological_cv", "roc_auc"): "cv_roc_auc", ("chronological_cv", "pr_auc"): "cv_pr_auc",
            ("calibration", "brier"): "test_brier", ("calibration", "log_loss"): "test_log_loss",
            ("calibration", "ece"): "test_ece"}


def _headline(session: Session, model_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, float | None]]:
    out: dict[uuid.UUID, dict[str, float | None]] = {m: {} for m in model_ids}
    rows = session.scalars(select(ModelEvaluation).where(
        ModelEvaluation.model_version_id.in_(model_ids),
        ModelEvaluation.evaluation_type.in_(["holdout_test", "chronological_cv", "calibration"]),
        ModelEvaluation.segment.is_(None))).all()
    for e in rows:
        if e.evaluation_type == "calibration" and e.dataset_split != "test_calibrated":
            continue
        for (etype, metric), key in HEADLINE.items():
            if e.evaluation_type == etype and getattr(e, metric) is not None:
                out[e.model_version_id][key] = getattr(e, metric)
    return out


def list_models(session: Session) -> list[dict[str, Any]]:
    models = session.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())).all()
    headlines = _headline(session, [m.id for m in models])
    return [{**as_dict(m), "headline": headlines[m.id]} for m in models]


def get_model(session: Session, version: str) -> ModelVersion | None:
    return session.scalar(select(ModelVersion).where(ModelVersion.version == version))


def production_model(session: Session) -> ModelVersion | None:
    return session.scalar(select(ModelVersion).where(ModelVersion.stage == "production"))


def model_detail(session: Session, model: ModelVersion) -> dict[str, Any]:
    meta = model.metadata_ or {}
    lineage = {"mlflow_run_id": model.mlflow_run_id, "mlflow_model": model.mlflow_model_name,
               "mlflow_model_version": model.mlflow_model_version, "artifact_uri": model.artifact_uri,
               "train_editions": model.train_editions, "test_edition": model.test_edition,
               "feature_version": model.feature_version, "git_commit": meta.get("git_commit"),
               "datasets": meta.get("datasets"), "parent_version": meta.get("parent_version"),
               "training_pipeline": meta.get("training_pipeline"), "calibration_fitted_on": meta.get("calibration_fitted_on"),
               "environment": meta.get("environment")}
    return {**as_dict(model), "headline": _headline(session, [model.id])[model.id], "lineage": lineage}


def evaluations(session: Session, model_id: uuid.UUID, types: list[str] | None = None) -> list[ModelEvaluation]:
    query = select(ModelEvaluation).where(ModelEvaluation.model_version_id == model_id)
    if types:
        query = query.where(ModelEvaluation.evaluation_type.in_(types))
    return list(session.scalars(query.order_by(ModelEvaluation.evaluation_type, ModelEvaluation.edition_number,
                                               ModelEvaluation.segment)))


def _run_dict(run: ModelMonitoringRun, version: str) -> dict[str, Any]:
    return {**as_dict(run), "model_version": version}


def monitoring_runs(session: Session, run_type: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    query = (select(ModelMonitoringRun, ModelVersion.version)
             .join(ModelVersion, ModelVersion.id == ModelMonitoringRun.model_version_id))
    if run_type:
        query = query.where(ModelMonitoringRun.run_type == run_type)
    rows = session.execute(query.order_by(ModelMonitoringRun.started_at.desc()).limit(limit)).all()
    return [_run_dict(r, v) for r, v in rows]


def latest_run(session: Session, run_type: str, model_id: uuid.UUID | None = None) -> dict[str, Any] | None:
    query = (select(ModelMonitoringRun, ModelVersion.version)
             .join(ModelVersion, ModelVersion.id == ModelMonitoringRun.model_version_id)
             .where(ModelMonitoringRun.run_type == run_type, ModelMonitoringRun.status == "succeeded"))
    if model_id is not None:
        query = query.where(ModelMonitoringRun.model_version_id == model_id)
    row = session.execute(query.order_by(ModelMonitoringRun.started_at.desc()).limit(1)).first()
    return _run_dict(row[0], row[1]) if row else None


def get_run(session: Session, run_id: uuid.UUID) -> dict[str, Any] | None:
    row = session.execute(select(ModelMonitoringRun, ModelVersion.version)
                          .join(ModelVersion, ModelVersion.id == ModelMonitoringRun.model_version_id)
                          .where(ModelMonitoringRun.id == run_id)).first()
    return _run_dict(row[0], row[1]) if row else None


def drift_metrics(session: Session, run_id: uuid.UUID) -> list[DriftMetric]:
    return list(session.scalars(select(DriftMetric).where(DriftMetric.monitoring_run_id == run_id)
                                .order_by(DriftMetric.drift_type.desc(), DriftMetric.psi.desc().nulls_last())))


def model_history(session: Session) -> list[ModelVersion]:
    return list(session.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())))


# ------------------------------------------------------------------ notifications
def notifications(session: Session, user_id: uuid.UUID, unread_only: bool, limit: int) -> list[Notification]:
    query = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    return list(session.scalars(query.order_by(Notification.created_at.desc()).limit(limit)))


def mark_read(session: Session, user_id: uuid.UUID, notification_id: int | None) -> int:
    from sqlalchemy import func

    query = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if notification_id is not None:
        query = query.where(Notification.id == notification_id)
    return int(session.execute(query.values(read_at=func.now())).rowcount or 0)


# ------------------------------------------------------------------ administration
def users(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(select(Profile, UserRole.role).join(UserRole, UserRole.user_id == Profile.id, isouter=True)
                           .order_by(Profile.created_at)).all()
    return [{**as_dict(p), "role": role} for p, role in rows]


def audit_logs(session: Session, entity_type: str | None, offset: int, limit: int) -> tuple[list[dict], int]:
    from sqlalchemy import func

    conditions = [AuditLog.entity_type == entity_type] if entity_type else []
    total = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = session.execute(select(AuditLog, Profile.email).join(Profile, Profile.id == AuditLog.actor_id, isouter=True)
                           .where(*conditions).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                           .offset(offset).limit(limit)).all()
    return [{**as_dict(a), "actor_email": email} for a, email in rows], int(total)
