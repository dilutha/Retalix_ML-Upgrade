"""Predictions, SHAP explanations and what-if scenarios.

Every probability returned here was computed by the Python inference service (InferenceService), which calls
the validated `product_discontinuation` package. Results are stored with model and feature versions.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status

from retalix_ml.inference import InferenceService, ProductNotFoundError, ScenarioError, ScenarioInputs

from ..authentication.dependencies import Analyst, CurrentUser, ServiceDB, UserDB
from ..core.errors import ConflictError, NotFoundError, UnprocessableError
from ..database.models import CatalogueEdition, ProductPrediction
from ..repositories import catalogue as catalogue_repo
from ..repositories import predictions as repo
from ..schemas.catalogue import ProductListItem
from ..schemas.common import Page
from ..schemas.predictions import (
    ExplanationCreate,
    ExplanationOut,
    PredictionCreate,
    PredictionOut,
    ScenarioDefaultsOut,
    WhatIfRequest,
    WhatIfResponse,
)
from ..services.model_provider import get_inference, provider
from .catalogue import ProductQuery

router = APIRouter(tags=["predictions"])
Inference = Annotated[InferenceService, Depends(get_inference)]
PARITY_TOLERANCE = 1e-9


def _labels_available(db, edition: int) -> bool:
    row = db.get(CatalogueEdition, edition)
    return bool(row and row.label_status == "final")


def _prediction_out(db, row: ProductPrediction, version: str, warnings: list[str] | None = None,
                    notes: list[str] | None = None) -> PredictionOut:
    labels = _labels_available(db, row.edition_number)
    return PredictionOut(
        id=row.id, edition_number=row.edition_number, product_key=row.product_key, probability=row.probability,
        raw_probability=row.raw_probability, risk_band=row.risk_band, flagged=row.flagged,
        decision_threshold=row.decision_threshold, medium_floor=row.medium_floor, model_version=version,
        feature_version=row.feature_version, horizon=row.horizon, source=row.source, scored_at=row.scored_at,
        features=row.features, input_warnings=warnings or [], input_notes=notes or [], labels_available=labels,
        actual_outcome=repo.outcome(db, row.edition_number, row.product_key) if labels else None)


class RiskQuery(ProductQuery):
    sort: catalogue_repo.SortField = "probability"
    order: Literal["asc", "desc"] = "desc"


@router.get("/predictions", response_model=Page[ProductListItem],
            summary="Product risk explorer: current predictions with filters (default: highest risk first)")
def list_predictions(_: CurrentUser, db: UserDB, q: Annotated[RiskQuery, Query()]) -> dict:
    items, total = catalogue_repo.list_products(db, q.filters(require_prediction=True), q.sort, q.order == "desc",
                                                q.offset, q.page_size)
    return {"items": items, "total": total, "page": q.page, "page_size": q.page_size}


@router.post("/predictions", response_model=PredictionOut, status_code=status.HTTP_201_CREATED,
             summary="Score one product-edition now with the served model")
def create_prediction(body: PredictionCreate, user: Analyst, service_db: ServiceDB, inference: Inference) -> PredictionOut:
    try:
        result = inference.predict_product(body.edition_number, body.product_key)
    except ProductNotFoundError as err:
        raise NotFoundError(str(err)) from err
    model_id = provider.model_version_id(service_db)
    row = repo.insert_prediction(service_db, result, model_id, "api", user.user_id)
    return _prediction_out(service_db, row, result.model_version, result.input_warnings, result.input_notes)


@router.get("/predictions/product/{product_key}", response_model=list[PredictionOut],
            summary="Stored predictions for a product (batch and on-demand)")
def product_predictions(product_key: int, _: CurrentUser, db: UserDB,
                        include_what_if: bool = False) -> list[PredictionOut]:
    return [_prediction_out(db, row, version)
            for row, version in repo.predictions_for_product(db, product_key, include_what_if)]


@router.get("/predictions/{prediction_id}", response_model=PredictionOut, summary="One stored prediction")
def get_prediction(prediction_id: int, _: CurrentUser, db: UserDB) -> PredictionOut:
    found = repo.get_prediction(db, prediction_id)
    if found is None:
        raise NotFoundError(f"Prediction {prediction_id} was not found.")
    return _prediction_out(db, *found)


def _explanation_out(row, cached: bool) -> ExplanationOut:
    return ExplanationOut(prediction_id=row.prediction_id, method=row.method, base_value=row.base_value,
                          probability=row.probability, contributions=row.contributions, raising=row.raising,
                          lowering=row.lowering, summary=row.summary, recommendations=row.recommendations,
                          additivity_error=row.additivity_error, explainer_config=row.explainer_config,
                          computed_at=row.computed_at, cached=cached)


@router.post("/explanations", response_model=ExplanationOut,
             summary="SHAP explanation of a stored prediction (computed once, then cached)")
def create_explanation(body: ExplanationCreate, _: CurrentUser, db: UserDB, service_db: ServiceDB,
                       inference: Inference) -> ExplanationOut:
    found = repo.get_prediction(db, body.prediction_id)  # read under RLS: proves the caller may see it
    if found is None:
        raise NotFoundError(f"Prediction {body.prediction_id} was not found.")
    prediction, version = found
    cached = repo.get_explanation(db, prediction.id)
    if cached is not None:
        return _explanation_out(cached, cached=True)
    if version != inference.model_version or prediction.feature_version != inference.feature_version:
        raise ConflictError(f"This prediction was made by model {version}; the served model is "
                            f"{inference.model_version}, so it cannot be explained faithfully.")
    frame = inference.features_frame(prediction.features, prediction.edition_number, prediction.product_key)
    rescored = inference.predict_from_features(prediction.features, prediction.edition_number, prediction.product_key)
    if abs(rescored.probability - prediction.probability) > PARITY_TOLERANCE:
        raise ConflictError("The stored prediction could not be reproduced; explanation refused.")
    result = inference.explain_features(frame)
    saved = repo.save_explanation(service_db, prediction.id, result)
    return _explanation_out(saved, cached=False)


@router.get("/explanations/{prediction_id}", response_model=ExplanationOut, summary="A cached SHAP explanation")
def get_explanation(prediction_id: int, _: CurrentUser, db: UserDB) -> ExplanationOut:
    row = repo.get_explanation(db, prediction_id)
    if row is None:
        raise NotFoundError("No explanation has been computed for this prediction yet.")
    return _explanation_out(row, cached=True)


@router.get("/what-if/defaults", response_model=ScenarioDefaultsOut,
            summary="The product's actual figures at the prediction point (pre-fills a scenario)")
def what_if_defaults(_: Analyst, inference: Inference, edition_number: int, product_key: int) -> dict[str, Any]:
    try:
        return {"edition_number": edition_number, "product_key": product_key,
                **inference.scenario_defaults(edition_number, product_key)}
    except ProductNotFoundError as err:
        raise NotFoundError(str(err)) from err


@router.post("/what-if", response_model=WhatIfResponse, status_code=status.HTTP_201_CREATED,
             summary="Re-score an edited copy of a product through the same feature code as training")
def what_if(body: WhatIfRequest, user: Analyst, service_db: ServiceDB, inference: Inference) -> WhatIfResponse:
    inputs = ScenarioInputs(actuals=body.actuals, forecast=body.forecast, price=body.price,
                            actuals_4_weeks_earlier=body.actuals_4_weeks_earlier,
                            forecast_4_weeks_earlier=body.forecast_4_weeks_earlier,
                            weeks_listed=body.weeks_listed, new_to_range=body.new_to_range)
    try:
        baseline, scenario, explanation = inference.what_if(body.edition_number, body.product_key, inputs,
                                                            explain=body.explain)
    except ProductNotFoundError as err:
        raise NotFoundError(str(err)) from err
    except ScenarioError as err:
        raise UnprocessableError(f"This scenario could not be scored: {err}") from err
    model_id = provider.model_version_id(service_db)
    row = repo.insert_prediction(service_db, scenario, model_id, "what_if", user.user_id, scenario=inputs.as_dict())
    return WhatIfResponse(
        prediction_id=row.id, baseline_probability=baseline.probability, baseline_risk_band=baseline.risk_band,
        probability=scenario.probability, risk_band=scenario.risk_band, flagged=scenario.flagged,
        delta=scenario.probability - baseline.probability, model_version=scenario.model_version,
        feature_version=scenario.feature_version, scored_at=row.scored_at, features=scenario.features,
        input_warnings=scenario.input_warnings, input_notes=scenario.input_notes,
        raising=explanation.raising if explanation else [], lowering=explanation.lowering if explanation else [],
        summary=explanation.summary if explanation else None)
