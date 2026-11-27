from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from .common import RiskBand, Schema


class PredictionCreate(Schema):
    edition_number: int = Field(gt=0)
    product_key: int = Field(gt=0)


class PredictionOut(Schema):
    id: int
    edition_number: int
    product_key: int
    probability: float = Field(description="Platt-calibrated probability of DiscontinuedTF = 1")
    raw_probability: float | None
    risk_band: RiskBand
    flagged: bool
    decision_threshold: float
    medium_floor: float
    model_version: str
    feature_version: str
    horizon: int
    source: str
    scored_at: datetime
    features: dict[str, Any]
    input_warnings: list[str] = []
    input_notes: list[str] = []
    labels_available: bool = Field(description="False for censored editions: no accuracy can be computed")
    actual_outcome: bool | None = None


class FactorOut(Schema):
    feature: str
    label: str
    contribution: float
    sentence: str


class ContributionOut(Schema):
    feature: str
    label: str
    value: Any
    contribution: float
    negligible: bool


class ExplanationCreate(Schema):
    prediction_id: int = Field(gt=0)


class ExplanationOut(Schema):
    prediction_id: int
    method: str
    base_value: float
    probability: float
    contributions: list[ContributionOut]
    raising: list[FactorOut]
    lowering: list[FactorOut]
    summary: str | None
    recommendations: list[str]
    additivity_error: float | None
    explainer_config: dict[str, Any]
    computed_at: datetime
    cached: bool = False


class WhatIfRequest(Schema):
    edition_number: int = Field(gt=0)
    product_key: int = Field(gt=0)
    actuals: float | None = Field(None, ge=0, description="Average weekly sales at the prediction week")
    forecast: float | None = Field(None, ge=0)
    price: float | None = Field(None, ge=0, description="A price of 0 is treated as not recorded")
    actuals_4_weeks_earlier: float | None = Field(None, ge=0)
    forecast_4_weeks_earlier: float | None = Field(None, ge=0)
    weeks_listed: int | None = Field(None, ge=1, le=24)
    new_to_range: bool = False
    explain: bool = True

    @model_validator(mode="after")
    def _finite(self):
        for name in ("actuals", "forecast", "price", "actuals_4_weeks_earlier", "forecast_4_weeks_earlier"):
            value = getattr(self, name)
            if value is not None and value != value:  # NaN
                raise ValueError(f"{name} must be a number")
        return self


class ScenarioDefaultsOut(Schema):
    edition_number: int
    product_key: int
    actuals: float
    forecast: float
    price: float
    actuals_4_weeks_earlier: float | None
    forecast_4_weeks_earlier: float | None
    weeks_listed: int
    max_weeks_listed: int
    has_earlier_point: bool


class WhatIfResponse(Schema):
    prediction_id: int
    baseline_probability: float
    baseline_risk_band: RiskBand
    probability: float
    risk_band: RiskBand
    flagged: bool
    delta: float
    model_version: str
    feature_version: str
    scored_at: datetime
    features: dict[str, Any]
    input_warnings: list[str]
    input_notes: list[str]
    raising: list[FactorOut] = []
    lowering: list[FactorOut] = []
    summary: str | None = None
    disclaimer: str = ("Shows how the model responds to the entered figures. It is not a forecast of what "
                       "would happen to the product.")
