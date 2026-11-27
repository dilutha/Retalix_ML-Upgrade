"""SQLAlchemy models mirroring supabase/migrations (the migrations are the schema's source of truth).

`tests/test_schema_parity.py` reflects the migrated database and fails if these models drift from it.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, REAL, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


AppRole = ENUM("admin", "planner", "analyst", "viewer", name="app_role", create_type=False)
RiskBand = ENUM("Low", "Medium", "High", name="risk_band", create_type=False)
ReviewStatus = ENUM("pending", "in_review", "reviewed", "escalated", name="review_status", create_type=False)
ReviewDecision = ENUM("retain", "discontinue", "monitor", name="review_decision", create_type=False)
ModelStage = ENUM("candidate", "approved", "production", "archived", "rejected", name="model_stage",
                  create_type=False)
LabelStatus = ENUM("final", "censored", name="label_status", create_type=False)
RunStatus = ENUM("running", "succeeded", "failed", name="run_status", create_type=False)

TS = DateTime(timezone=True)
JSONB_NULLABLE = JSONB(none_as_null=True)  # Python None -> SQL NULL (not JSON null)


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"), primary_key=True)
    role: Mapped[str] = mapped_column(AppRole, server_default="viewer")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    granted_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class CatalogueEdition(Base):
    __tablename__ = "catalogue_editions"
    edition_number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    season: Mapped[str] = mapped_column(Text)
    label_status: Mapped[str] = mapped_column(LabelStatus)
    first_week: Mapped[int] = mapped_column(SmallInteger)
    last_week: Mapped[int] = mapped_column(SmallInteger)
    product_count: Mapped[int] = mapped_column(Integer, server_default="0")
    discontinued_count: Mapped[int | None] = mapped_column(Integer)
    weekly_rows: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Supplier(Base):
    __tablename__ = "suppliers"
    supplier_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ProductCategory(Base):
    __tablename__ = "product_categories"
    code: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Department(Base):
    __tablename__ = "departments"
    code: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Product(Base):
    __tablename__ = "products"
    product_key: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("suppliers.supplier_id"))
    hierarchy_level1: Mapped[int] = mapped_column(Integer, ForeignKey("product_categories.code"))
    hierarchy_level2: Mapped[int] = mapped_column(Integer, ForeignKey("departments.code"))
    sourcing: Mapped[str] = mapped_column(Text)
    is_seasonal: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ProductEditionRecord(Base):
    __tablename__ = "product_edition_records"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    edition_number: Mapped[int] = mapped_column(Integer, ForeignKey("catalogue_editions.edition_number"))
    product_key: Mapped[int] = mapped_column(Integer, ForeignKey("products.product_key"))
    spring_summer: Mapped[bool] = mapped_column(Boolean)
    discontinued: Mapped[bool | None] = mapped_column(Boolean)
    first_week: Mapped[int] = mapped_column(SmallInteger)
    last_week: Mapped[int] = mapped_column(SmallInteger)
    weeks_observed: Mapped[int] = mapped_column(SmallInteger)
    latest_status: Mapped[str | None] = mapped_column(Text)
    latest_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    avg_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    avg_actuals_per_week: Mapped[float | None] = mapped_column(Double)
    avg_forecast_per_week: Mapped[float | None] = mapped_column(Double)
    total_actuals: Mapped[float | None] = mapped_column(Double)
    total_forecast: Mapped[float | None] = mapped_column(Double)
    weekly_actuals: Mapped[list[float | None]] = mapped_column(ARRAY(REAL))
    weekly_forecast: Mapped[list[float | None]] = mapped_column(ARRAY(REAL))
    weekly_price: Mapped[list[float | None]] = mapped_column(ARRAY(REAL))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    version: Mapped[str] = mapped_column(Text, unique=True)
    mlflow_model_name: Mapped[str | None] = mapped_column(Text)
    mlflow_model_version: Mapped[str | None] = mapped_column(Text)
    mlflow_run_id: Mapped[str | None] = mapped_column(Text)
    algorithm: Mapped[str] = mapped_column(Text)
    horizon: Mapped[int] = mapped_column(SmallInteger)
    feature_version: Mapped[str] = mapped_column(Text)
    calibration_method: Mapped[str | None] = mapped_column(Text)
    calibration_version: Mapped[str | None] = mapped_column(Text)
    calibration_params: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    decision_threshold: Mapped[float] = mapped_column(Double)
    medium_floor: Mapped[float] = mapped_column(Double)
    feature_columns: Mapped[list] = mapped_column(JSONB)
    train_editions: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    test_edition: Mapped[int | None] = mapped_column(Integer)
    sklearn_version: Mapped[str | None] = mapped_column(Text)
    trained_at: Mapped[datetime | None] = mapped_column(TS)
    calibrated_at: Mapped[datetime | None] = mapped_column(TS)
    stage: Mapped[str] = mapped_column(ModelStage, server_default="candidate")
    approval: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    approved_at: Mapped[datetime | None] = mapped_column(TS)
    promoted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    promoted_at: Mapped[datetime | None] = mapped_column(TS)
    artifact_uri: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    model_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("model_versions.id"))
    evaluation_type: Mapped[str] = mapped_column(Text)
    dataset_split: Mapped[str] = mapped_column(Text)
    edition_number: Mapped[int | None] = mapped_column(Integer)
    segment: Mapped[str | None] = mapped_column(Text)
    n: Mapped[int | None] = mapped_column(Integer)
    roc_auc: Mapped[float | None] = mapped_column(Double)
    pr_auc: Mapped[float | None] = mapped_column(Double)
    brier: Mapped[float | None] = mapped_column(Double)
    log_loss: Mapped[float | None] = mapped_column(Double)
    ece: Mapped[float | None] = mapped_column(Double)
    precision_score: Mapped[float | None] = mapped_column(Double)
    recall_score: Mapped[float | None] = mapped_column(Double)
    f1_score: Mapped[float | None] = mapped_column(Double)
    metrics: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ProductPrediction(Base):
    __tablename__ = "product_predictions"
    __table_args__ = (ForeignKeyConstraint(["edition_number", "product_key"],
                                           ["product_edition_records.edition_number",
                                            "product_edition_records.product_key"]),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    edition_number: Mapped[int] = mapped_column(Integer)
    product_key: Mapped[int] = mapped_column(Integer)
    model_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("model_versions.id"))
    feature_version: Mapped[str] = mapped_column(Text)
    horizon: Mapped[int] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(Text)
    scoring_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    probability: Mapped[float] = mapped_column(Double)
    raw_probability: Mapped[float | None] = mapped_column(Double)
    risk_band: Mapped[str] = mapped_column(RiskBand)
    flagged: Mapped[bool] = mapped_column(Boolean)
    decision_threshold: Mapped[float] = mapped_column(Double)
    medium_floor: Mapped[float] = mapped_column(Double)
    features: Mapped[dict] = mapped_column(JSONB)
    scenario: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    scored_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PredictionExplanation(Base):
    __tablename__ = "prediction_explanations"
    prediction_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("product_predictions.id"), primary_key=True,
                                               autoincrement=False)
    method: Mapped[str] = mapped_column(Text)
    base_value: Mapped[float] = mapped_column(Double)
    probability: Mapped[float] = mapped_column(Double)
    contributions: Mapped[list] = mapped_column(JSONB)
    raising: Mapped[list] = mapped_column(JSONB, server_default="[]")
    lowering: Mapped[list] = mapped_column(JSONB, server_default="[]")
    summary: Mapped[str | None] = mapped_column(Text)
    recommendations: Mapped[list] = mapped_column(JSONB, server_default="[]")
    explainer_config: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    additivity_error: Mapped[float | None] = mapped_column(Double)
    computed_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PlannerReview(Base):
    __tablename__ = "planner_reviews"
    __table_args__ = (ForeignKeyConstraint(["edition_number", "product_key"],
                                           ["product_edition_records.edition_number",
                                            "product_edition_records.product_key"]),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    edition_number: Mapped[int] = mapped_column(Integer)
    product_key: Mapped[int] = mapped_column(Integer)
    prediction_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("product_predictions.id"))
    status: Mapped[str] = mapped_column(ReviewStatus, server_default="pending")
    decision: Mapped[str | None] = mapped_column(ReviewDecision)
    is_override: Mapped[bool] = mapped_column(Boolean, server_default="false")
    override_reason: Mapped[str | None] = mapped_column(Text)
    decision_note: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class PlannerReviewHistory(Base):
    __tablename__ = "planner_review_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    review_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("planner_reviews.id"))
    event_type: Mapped[str] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(ReviewStatus)
    to_status: Mapped[str | None] = mapped_column(ReviewStatus)
    decision: Mapped[str | None] = mapped_column(ReviewDecision)
    is_override: Mapped[bool | None] = mapped_column(Boolean)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    comment: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ModelMonitoringRun(Base):
    __tablename__ = "model_monitoring_runs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    model_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("model_versions.id"))
    edition_number: Mapped[int] = mapped_column(Integer, ForeignKey("catalogue_editions.edition_number"))
    run_type: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(RunStatus, server_default="running")
    started_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    n_predictions: Mapped[int | None] = mapped_column(Integer)
    labels_available: Mapped[bool] = mapped_column(Boolean)
    mean_probability: Mapped[float | None] = mapped_column(Double)
    predicted_positive_rate: Mapped[float | None] = mapped_column(Double)
    share_high: Mapped[float | None] = mapped_column(Double)
    share_medium: Mapped[float | None] = mapped_column(Double)
    share_low: Mapped[float | None] = mapped_column(Double)
    prediction_psi: Mapped[float | None] = mapped_column(Double)
    performance: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    calibration: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    alerts: Mapped[list] = mapped_column(JSONB, server_default="[]")
    alert_level: Mapped[str] = mapped_column(Text, server_default="ok")
    mlflow_run_id: Mapped[str | None] = mapped_column(Text)
    triggered_by: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class DriftMetric(Base):
    __tablename__ = "drift_metrics"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    monitoring_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("model_monitoring_runs.id"))
    drift_type: Mapped[str] = mapped_column(Text)
    feature: Mapped[str] = mapped_column(Text)
    psi: Mapped[float | None] = mapped_column(Double)
    status: Mapped[str] = mapped_column(Text)
    is_structural: Mapped[bool] = mapped_column(Boolean, server_default="false")
    note: Mapped[str | None] = mapped_column(Text)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    storage_bucket: Mapped[str] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    row_count: Mapped[int | None] = mapped_column(BigInteger)
    editions: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    schema: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class DataIngestionRun(Base):
    __tablename__ = "data_ingestion_runs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    catalogue_dataset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"))
    products_dataset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"))
    status: Mapped[str] = mapped_column(RunStatus, server_default="running")
    started_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    rows_read: Mapped[int | None] = mapped_column(BigInteger)
    products_written: Mapped[int | None] = mapped_column(Integer)
    product_editions_written: Mapped[int | None] = mapped_column(Integer)
    validation_report: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    error: Mapped[str | None] = mapped_column(Text)
    triggered_by: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[str] = mapped_column(Text)
    before: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    after: Mapped[dict | None] = mapped_column(JSONB_NULLABLE)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


def as_dict(obj: Any) -> dict[str, Any]:
    return {c.key: getattr(obj, c.key) for c in obj.__mapper__.column_attrs}
