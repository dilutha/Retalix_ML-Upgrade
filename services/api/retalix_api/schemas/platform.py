"""Schemas for auth, dashboard, models, monitoring, notifications and administration."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from .common import Role, Schema


class MeOut(Schema):
    id: UUID
    email: str
    full_name: str | None
    role: Role
    permissions: list[str]


# ------------------------------------------------------------------ dashboard
class RiskCounts(Schema):
    high: int
    medium: int
    low: int
    total: int


class TrendPoint(Schema):
    edition_number: int
    season: str
    label_status: str
    product_count: int
    discontinued_count: int | None
    discontinuation_rate: float | None
    predicted_high_share: float | None = None


class HistogramBin(Schema):
    lower: float
    upper: float
    count: int


class SegmentRisk(Schema):
    key: int
    products: int
    high: int
    medium: int
    low: int
    mean_probability: float
    high_share: float
    actual_rate: float | None = None


class ModelHealth(Schema):
    model_version: str | None
    algorithm: str | None
    calibration_method: str | None
    stage: str | None
    last_monitoring_at: datetime | None
    alert_level: str | None
    alerts: int
    prediction_psi: float | None
    labels_available: bool | None


class DashboardOut(Schema):
    edition_number: int | None
    edition_label_status: str | None
    total_products: int
    total_editions: int
    products_in_edition: int
    model_flagged: int
    reviews_open: int
    risk: RiskCounts
    mean_probability: float | None
    trend: list[TrendPoint]
    probability_histogram: list[HistogramBin]
    departments: list[SegmentRisk]
    suppliers: list[SegmentRisk]
    model_health: ModelHealth


# ------------------------------------------------------------------ models
class EvaluationOut(Schema):
    evaluation_type: str
    dataset_split: str
    edition_number: int | None
    segment: str | None
    n: int | None
    roc_auc: float | None
    pr_auc: float | None
    brier: float | None
    log_loss: float | None
    ece: float | None
    precision_score: float | None
    recall_score: float | None
    f1_score: float | None
    metrics: dict[str, Any]


class ModelVersionOut(Schema):
    id: UUID
    version: str
    stage: str
    algorithm: str
    horizon: int
    feature_version: str
    calibration_method: str | None
    calibration_version: str | None
    calibration_params: dict | None
    decision_threshold: float
    medium_floor: float
    train_editions: list[int]
    test_edition: int | None
    sklearn_version: str | None
    trained_at: datetime | None
    calibrated_at: datetime | None
    promoted_at: datetime | None
    approved_at: datetime | None
    mlflow_model_name: str | None
    mlflow_model_version: str | None
    mlflow_run_id: str | None
    artifact_uri: str | None
    created_at: datetime
    headline: dict[str, float | None] = Field(default_factory=dict)


class ModelDetailOut(ModelVersionOut):
    feature_columns: list[str]
    approval: dict | None
    lineage: dict[str, Any]
    serving: dict[str, Any] | None = None


class ModelMetricsOut(Schema):
    version: str
    evaluations: list[EvaluationOut]


# ------------------------------------------------------------------ monitoring
class AlertOut(Schema):
    category: str
    severity: str
    message: str
    metric: str | None = None
    value: float | None = None
    threshold: float | None = None


class MonitoringRunOut(Schema):
    id: UUID
    model_version: str
    edition_number: int
    run_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    n_predictions: int | None
    labels_available: bool
    mean_probability: float | None
    predicted_positive_rate: float | None
    share_high: float | None
    share_medium: float | None
    share_low: float | None
    prediction_psi: float | None
    performance: dict | None
    calibration: dict | None
    alerts: list[AlertOut]
    alert_level: str
    mlflow_run_id: str | None


class DriftMetricOut(Schema):
    drift_type: str
    feature: str
    psi: float | None
    status: str
    is_structural: bool
    note: str | None


class DriftOut(Schema):
    run: MonitoringRunOut | None
    metrics: list[DriftMetricOut]
    thresholds: dict[str, float]


class ModelHistoryItem(Schema):
    version: str
    stage: str
    promoted_at: datetime | None
    created_at: datetime


class MonitoringOverviewOut(Schema):
    production_model: str | None
    latest_live: MonitoringRunOut | None
    latest_backtest: MonitoringRunOut | None
    alerts: list[AlertOut]
    model_history: list[ModelHistoryItem]
    performance_by_edition: list[EvaluationOut]
    notes: list[str]


class CalibrationOut(Schema):
    model_version: str | None
    evaluations: list[EvaluationOut]
    reliability: list[dict[str, Any]]
    backtest: dict | None
    calibrator: dict | None
    notes: list[str]


# ------------------------------------------------------------------ notifications / admin
class NotificationOut(Schema):
    id: int
    kind: str
    title: str
    body: str | None
    link: str | None
    read_at: datetime | None
    created_at: datetime


class UserOut(Schema):
    id: UUID
    email: str
    full_name: str | None
    role: Role | None
    is_active: bool
    created_at: datetime


class UserUpdate(Schema):
    role: Role | None = None
    is_active: bool | None = None
    full_name: str | None = Field(None, max_length=200)


class ProfileUpdate(Schema):
    full_name: str = Field(min_length=1, max_length=200)


class AuditLogOut(Schema):
    id: int
    actor_id: UUID | None
    actor_email: str | None = None
    action: str
    entity_type: str
    entity_id: str
    before: dict | None
    after: dict | None
    created_at: datetime
