"""Prediction and explanation persistence (written by the service identity only)."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from retalix_ml.inference.service import ExplanationResult, PredictionResult

from ..database.models import ModelVersion, PredictionExplanation, ProductEditionRecord, ProductPrediction


def insert_prediction(session: Session, result: PredictionResult, model_version_id: uuid.UUID, source: str,
                      created_by: uuid.UUID | None, scenario: dict[str, Any] | None = None) -> ProductPrediction:
    row = ProductPrediction(
        edition_number=result.edition_number, product_key=result.product_key, model_version_id=model_version_id,
        feature_version=result.feature_version, horizon=result.horizon, source=source,
        probability=result.probability, raw_probability=result.raw_probability, risk_band=result.risk_band,
        flagged=result.flagged, decision_threshold=result.decision_threshold, medium_floor=result.medium_floor,
        features=result.features, scenario=scenario, is_current=False, created_by=created_by)
    session.add(row)
    session.flush()
    return row


def get_prediction(session: Session, prediction_id: int) -> tuple[ProductPrediction, str] | None:
    row = session.execute(select(ProductPrediction, ModelVersion.version)
                          .join(ModelVersion, ModelVersion.id == ProductPrediction.model_version_id)
                          .where(ProductPrediction.id == prediction_id)).first()
    return (row[0], row[1]) if row else None


def predictions_for_product(session: Session, product_key: int, include_what_if: bool = False,
                            limit: int = 100) -> list[tuple[ProductPrediction, str]]:
    query = (select(ProductPrediction, ModelVersion.version)
             .join(ModelVersion, ModelVersion.id == ProductPrediction.model_version_id)
             .where(ProductPrediction.product_key == product_key))
    if not include_what_if:
        query = query.where(ProductPrediction.source != "what_if")
    rows = session.execute(query.order_by(ProductPrediction.scored_at.desc(), ProductPrediction.id.desc())
                           .limit(limit)).all()
    return [(r[0], r[1]) for r in rows]


def current_prediction(session: Session, edition: int, product_key: int) -> ProductPrediction | None:
    return session.scalar(select(ProductPrediction).where(
        ProductPrediction.edition_number == edition, ProductPrediction.product_key == product_key,
        ProductPrediction.is_current))


def outcome(session: Session, edition: int, product_key: int) -> bool | None:
    return session.scalar(select(ProductEditionRecord.discontinued).where(
        ProductEditionRecord.edition_number == edition, ProductEditionRecord.product_key == product_key))


def get_explanation(session: Session, prediction_id: int) -> PredictionExplanation | None:
    return session.get(PredictionExplanation, prediction_id)


def save_explanation(session: Session, prediction_id: int, result: ExplanationResult) -> PredictionExplanation:
    row = PredictionExplanation(
        prediction_id=prediction_id, method=result.method, base_value=result.base_value,
        probability=result.probability, contributions=result.contributions, raising=result.raising,
        lowering=result.lowering, summary=result.summary, recommendations=result.recommendations,
        explainer_config=result.explainer_config, additivity_error=result.additivity_error)
    session.add(row)
    session.flush()
    session.refresh(row)
    return row
