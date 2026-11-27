from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from ..authentication.dependencies import CurrentUser, UserDB
from ..core.errors import NotFoundError
from ..repositories import catalogue as repo
from ..repositories import reviews as review_repo
from ..schemas.catalogue import (
    EditionOut,
    EditionRecordOut,
    LookupsOut,
    PredictionSummary,
    ProductDetailOut,
    ProductListItem,
    ProductOut,
    WeeklyPoint,
)
from ..schemas.common import Page, PageParams
from ..services.model_provider import provider

router = APIRouter(tags=["catalogue"])


class ProductQuery(PageParams):
    edition: int | None = None
    product_key: int | None = None
    supplier: int | None = None
    hierarchy_level1: int | None = None
    hierarchy_level2: int | None = None
    season: Literal["spring_summer", "autumn_winter"] | None = None
    discontinued: Literal["discontinued", "retained", "unknown"] | None = None
    risk_band: Literal["High", "Medium", "Low"] | None = None
    review_status: Literal["pending", "in_review", "reviewed", "escalated", "none"] | None = None
    sort: repo.SortField = "product_key"
    order: Literal["asc", "desc"] = "asc"

    def filters(self, require_prediction: bool = False) -> repo.ProductFilters:
        return repo.ProductFilters(edition=self.edition, product_key=self.product_key, supplier=self.supplier,
                                   hierarchy_level1=self.hierarchy_level1, hierarchy_level2=self.hierarchy_level2,
                                   season=self.season, discontinued=self.discontinued, risk_band=self.risk_band,
                                   review_status=self.review_status, require_prediction=require_prediction)


@router.get("/catalogues", response_model=list[EditionOut], summary="Catalogue editions with outcome statistics")
def list_catalogues(_: CurrentUser, db: UserDB) -> list[dict]:
    return repo.list_editions(db)


@router.get("/catalogues/lookups", response_model=LookupsOut, summary="Filter values for the catalogue explorer")
def lookups(_: CurrentUser, db: UserDB) -> dict:
    return repo.lookups(db)


@router.get("/products", response_model=Page[ProductListItem], summary="Search and filter the catalogue")
def list_products(_: CurrentUser, db: UserDB, q: Annotated[ProductQuery, Query()]) -> dict:
    items, total = repo.list_products(db, q.filters(), q.sort, q.order == "desc", q.offset, q.page_size)
    return {"items": items, "total": total, "page": q.page, "page_size": q.page_size}


def _weekly(record, horizon: int) -> list[WeeklyPoint]:
    points = []
    for i, (a, f, p) in enumerate(zip(record.weekly_actuals, record.weekly_forecast, record.weekly_price, strict=False)):
        week = record.first_week + i
        points.append(WeeklyPoint(week=week, actuals=a, forecast=f, price=p, used_for_prediction=week <= -horizon))
    return points


def _forecast_accuracy(record) -> float | None:
    if not record.total_forecast:
        return None
    return max(0.0, 1 - abs(record.total_forecast - (record.total_actuals or 0)) / record.total_forecast)


@router.get("/products/{product_key}", response_model=ProductDetailOut,
            summary="Product, catalogue history, weekly sales vs forecast and current predictions")
def get_product(product_key: int, _: CurrentUser, db: UserDB,
                edition: Annotated[int | None, Query(description="Edition to focus on; defaults to the latest")] = None
                ) -> ProductDetailOut:
    product = repo.get_product(db, product_key)
    if product is None:
        raise NotFoundError(f"Product {product_key} was not found.")
    horizon = provider.get().horizon if provider.loaded else 13
    records = repo.product_editions(db, product_key)
    if not records:
        raise NotFoundError(f"Product {product_key} is not listed in any catalogue edition.")
    selected = edition if edition is not None else records[-1][0].edition_number
    if selected not in {r.edition_number for r, _ in records}:
        raise NotFoundError(f"Product {product_key} is not listed in edition {selected}.")
    editions = [EditionRecordOut(
        edition_number=r.edition_number, season=e.season, label_status=e.label_status, discontinued=r.discontinued,
        first_week=r.first_week, last_week=r.last_week, weeks_observed=r.weeks_observed,
        latest_status=r.latest_status, latest_price=float(r.latest_price) if r.latest_price is not None else None,
        avg_price=float(r.avg_price) if r.avg_price is not None else None,
        avg_actuals_per_week=r.avg_actuals_per_week, avg_forecast_per_week=r.avg_forecast_per_week,
        total_actuals=r.total_actuals, total_forecast=r.total_forecast, forecast_accuracy=_forecast_accuracy(r),
        weekly=_weekly(r, horizon)) for r, e in records]
    predictions = [PredictionSummary(
        id=p.id, edition_number=p.edition_number, probability=p.probability, risk_band=p.risk_band,
        flagged=p.flagged, model_version=version, feature_version=p.feature_version, scored_at=p.scored_at,
        rank_percentile=repo.rank_percentile(db, p.edition_number, p.probability))
        for p, version in repo.product_current_predictions(db, product_key)]
    review = review_repo.find_review(db, selected, product_key)
    return ProductDetailOut(product=ProductOut.model_validate(product), editions=editions, predictions=predictions,
                            selected_edition=selected, horizon=horizon,
                            review_id=review.id if review else None, review_status=review.status if review else None)
