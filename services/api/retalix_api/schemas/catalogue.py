from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from .common import ReviewStatus, RiskBand, Schema


class EditionOut(Schema):
    edition_number: int
    season: str
    label_status: str
    first_week: int
    last_week: int
    product_count: int
    discontinued_count: int | None
    discontinuation_rate: float | None = Field(None, description="Null for censored editions (outcome unknown)")
    weekly_rows: int
    has_predictions: bool = False


class LookupsOut(Schema):
    editions: list[int]
    suppliers: list[int]
    hierarchy_level1: list[int]
    hierarchy_level2: list[int]
    seasons: list[str] = ["spring_summer", "autumn_winter"]
    risk_bands: list[str] = ["High", "Medium", "Low"]


class ProductListItem(Schema):
    edition_number: int
    product_key: int
    supplier_id: int
    hierarchy_level1: int
    hierarchy_level2: int
    sourcing: str
    is_seasonal: bool
    season: str
    discontinued: bool | None
    weeks_observed: int
    latest_price: float | None
    avg_actuals_per_week: float | None
    avg_forecast_per_week: float | None
    prediction_id: int | None = None
    probability: float | None = None
    risk_band: RiskBand | None = None
    flagged: bool | None = None
    review_id: UUID | None = None
    review_status: ReviewStatus | None = None


class WeeklyPoint(Schema):
    week: int = Field(description="WeeksOut (negative = weeks before the range refresh)")
    actuals: float | None
    forecast: float | None
    price: float | None
    used_for_prediction: bool


class EditionRecordOut(Schema):
    edition_number: int
    season: str
    label_status: str
    discontinued: bool | None
    first_week: int
    last_week: int
    weeks_observed: int
    latest_status: str | None
    latest_price: float | None
    avg_price: float | None
    avg_actuals_per_week: float | None
    avg_forecast_per_week: float | None
    total_actuals: float | None
    total_forecast: float | None
    forecast_accuracy: float | None = Field(None, description="1 - |forecast - actual| / forecast over observed weeks")
    weekly: list[WeeklyPoint]


class ProductOut(Schema):
    product_key: int
    supplier_id: int
    hierarchy_level1: int
    hierarchy_level2: int
    sourcing: str
    is_seasonal: bool


class PredictionSummary(Schema):
    id: int
    edition_number: int
    probability: float
    risk_band: RiskBand
    flagged: bool
    model_version: str
    feature_version: str
    scored_at: datetime
    rank_percentile: float | None = None


class ProductDetailOut(Schema):
    product: ProductOut
    editions: list[EditionRecordOut]
    predictions: list[PredictionSummary]
    selected_edition: int
    horizon: int
    review_id: UUID | None = None
    review_status: ReviewStatus | None = None
