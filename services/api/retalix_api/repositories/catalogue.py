"""Catalogue, product and dashboard queries."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Select, and_, case, distinct, func, select
from sqlalchemy.orm import Session

from ..database.models import (
    CatalogueEdition,
    Department,
    ModelMonitoringRun,
    ModelVersion,
    PlannerReview,
    Product,
    ProductCategory,
    ProductEditionRecord,
    ProductPrediction,
    Supplier,
)

SortField = Literal["product_key", "edition_number", "probability", "avg_actuals_per_week", "latest_price",
                    "supplier_id", "weeks_observed"]


@dataclass
class ProductFilters:
    edition: int | None = None
    product_key: int | None = None
    supplier: int | None = None
    hierarchy_level1: int | None = None
    hierarchy_level2: int | None = None
    season: str | None = None
    discontinued: str | None = None      # discontinued | retained | unknown
    risk_band: str | None = None
    review_status: str | None = None     # a status or "none"
    require_prediction: bool = False


def _season(spring_summer: bool) -> str:
    return "spring_summer" if spring_summer else "autumn_winter"


def list_editions(session: Session) -> list[dict[str, Any]]:
    predicted = set(session.scalars(select(distinct(ProductPrediction.edition_number))
                                    .where(ProductPrediction.is_current)).all())
    rows = session.scalars(select(CatalogueEdition).order_by(CatalogueEdition.edition_number)).all()
    return [{
        "edition_number": e.edition_number, "season": e.season, "label_status": e.label_status,
        "first_week": e.first_week, "last_week": e.last_week, "product_count": e.product_count,
        "discontinued_count": e.discontinued_count,
        "discontinuation_rate": (e.discontinued_count / e.product_count
                                 if e.label_status == "final" and e.product_count and e.discontinued_count is not None else None),
        "weekly_rows": e.weekly_rows, "has_predictions": e.edition_number in predicted,
    } for e in rows]


def lookups(session: Session) -> dict[str, list[int]]:
    return {
        "editions": list(session.scalars(select(CatalogueEdition.edition_number).order_by(CatalogueEdition.edition_number))),
        "suppliers": list(session.scalars(select(Supplier.supplier_id).order_by(Supplier.supplier_id))),
        "hierarchy_level1": list(session.scalars(select(ProductCategory.code).order_by(ProductCategory.code))),
        "hierarchy_level2": list(session.scalars(select(Department.code).order_by(Department.code))),
    }


def _product_query(filters: ProductFilters) -> Select:
    per, p, pp, r = ProductEditionRecord, Product, ProductPrediction, PlannerReview
    prediction_join = and_(pp.edition_number == per.edition_number, pp.product_key == per.product_key, pp.is_current)
    query = (
        select(per.edition_number, per.product_key, p.supplier_id, p.hierarchy_level1, p.hierarchy_level2,
               p.sourcing, p.is_seasonal, per.spring_summer, per.discontinued, per.weeks_observed,
               per.latest_price, per.avg_actuals_per_week, per.avg_forecast_per_week,
               pp.id.label("prediction_id"), pp.probability, pp.risk_band, pp.flagged,
               r.id.label("review_id"), r.status.label("review_status"))
        .select_from(per)
        .join(p, p.product_key == per.product_key)
        .join(pp, prediction_join, isouter=not filters.require_prediction)
        .join(r, and_(r.edition_number == per.edition_number, r.product_key == per.product_key), isouter=True)
    )
    conditions = []
    if filters.edition is not None:
        conditions.append(per.edition_number == filters.edition)
    if filters.product_key is not None:
        conditions.append(per.product_key == filters.product_key)
    if filters.supplier is not None:
        conditions.append(p.supplier_id == filters.supplier)
    if filters.hierarchy_level1 is not None:
        conditions.append(p.hierarchy_level1 == filters.hierarchy_level1)
    if filters.hierarchy_level2 is not None:
        conditions.append(p.hierarchy_level2 == filters.hierarchy_level2)
    if filters.season is not None:
        conditions.append(per.spring_summer.is_(filters.season == "spring_summer"))
    if filters.discontinued == "discontinued":
        conditions.append(per.discontinued.is_(True))
    elif filters.discontinued == "retained":
        conditions.append(per.discontinued.is_(False))
    elif filters.discontinued == "unknown":
        conditions.append(per.discontinued.is_(None))
    if filters.risk_band is not None:
        conditions.append(pp.risk_band == filters.risk_band)
    if filters.review_status == "none":
        conditions.append(r.id.is_(None))
    elif filters.review_status is not None:
        conditions.append(r.status == filters.review_status)
    return query.where(*conditions)


def list_products(session: Session, filters: ProductFilters, sort: SortField, descending: bool,
                  offset: int, limit: int) -> tuple[list[dict[str, Any]], int]:
    query = _product_query(filters)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    columns = {
        "product_key": ProductEditionRecord.product_key, "edition_number": ProductEditionRecord.edition_number,
        "probability": ProductPrediction.probability, "avg_actuals_per_week": ProductEditionRecord.avg_actuals_per_week,
        "latest_price": ProductEditionRecord.latest_price, "supplier_id": Product.supplier_id,
        "weeks_observed": ProductEditionRecord.weeks_observed,
    }
    column = columns[sort]
    order = column.desc().nulls_last() if descending else column.asc().nulls_last()
    rows = session.execute(query.order_by(order, ProductEditionRecord.edition_number.desc(),
                                          ProductEditionRecord.product_key).offset(offset).limit(limit)).mappings()
    items = []
    for row in rows:
        item = dict(row)
        item["season"] = _season(item.pop("spring_summer"))
        item["latest_price"] = float(item["latest_price"]) if item["latest_price"] is not None else None
        items.append(item)
    return items, int(total)


def get_product(session: Session, product_key: int) -> Product | None:
    return session.get(Product, product_key)


def product_editions(session: Session, product_key: int) -> list[tuple[ProductEditionRecord, CatalogueEdition]]:
    rows = session.execute(
        select(ProductEditionRecord, CatalogueEdition)
        .join(CatalogueEdition, CatalogueEdition.edition_number == ProductEditionRecord.edition_number)
        .where(ProductEditionRecord.product_key == product_key)
        .order_by(ProductEditionRecord.edition_number)).all()
    return [(r[0], r[1]) for r in rows]


def product_current_predictions(session: Session, product_key: int) -> list[tuple[ProductPrediction, str]]:
    rows = session.execute(
        select(ProductPrediction, ModelVersion.version)
        .join(ModelVersion, ModelVersion.id == ProductPrediction.model_version_id)
        .where(ProductPrediction.product_key == product_key, ProductPrediction.is_current)
        .order_by(ProductPrediction.edition_number)).all()
    return [(r[0], r[1]) for r in rows]


def rank_percentile(session: Session, edition: int, probability: float) -> float | None:
    below, total = session.execute(
        select(func.count().filter(ProductPrediction.probability < probability), func.count())
        .where(ProductPrediction.edition_number == edition, ProductPrediction.is_current)).one()
    return below / total if total else None


# ------------------------------------------------------------------ dashboard
def latest_scored_edition(session: Session) -> int | None:
    return session.scalar(select(func.max(ProductPrediction.edition_number)).where(ProductPrediction.is_current))


def dashboard(session: Session, edition: int | None) -> dict[str, Any]:
    pp, p, per = ProductPrediction, Product, ProductEditionRecord
    edition = edition if edition is not None else latest_scored_edition(session)
    edition_row = session.get(CatalogueEdition, edition) if edition is not None else None
    total_products = session.scalar(select(func.count(distinct(per.product_key)))) or 0
    total_editions = session.scalar(select(func.count()).select_from(CatalogueEdition)) or 0
    in_edition = session.scalar(select(func.count()).select_from(per).where(per.edition_number == edition)) or 0

    current = and_(pp.edition_number == edition, pp.is_current)
    counts = session.execute(select(
        func.count().filter(pp.risk_band == "High"), func.count().filter(pp.risk_band == "Medium"),
        func.count().filter(pp.risk_band == "Low"), func.count(), func.avg(pp.probability)).where(current)).one()
    reviews_open = session.scalar(select(func.count()).select_from(PlannerReview).where(
        PlannerReview.edition_number == edition,
        PlannerReview.status.in_(["pending", "in_review", "escalated"]))) or 0

    high_share = {e: s for e, s in session.execute(
        select(pp.edition_number, func.avg(case((pp.risk_band == "High", 1.0), else_=0.0)))
        .where(pp.is_current).group_by(pp.edition_number)).all()}
    trend = [{**e, "predicted_high_share": high_share.get(e["edition_number"])} for e in list_editions(session)]

    bins = 20
    bucket = func.least(func.floor(pp.probability * bins), bins - 1)
    hist: dict[int, int] = {int(b): int(n) for b, n in session.execute(
        select(bucket, func.count()).where(current).group_by(bucket)).all()}
    histogram = [{"lower": i / bins, "upper": (i + 1) / bins, "count": int(hist.get(i, 0))} for i in range(bins)]

    def segments(key_column, limit: int | None = None, order_by_high: bool = False):
        query = (select(key_column.label("key"), func.count().label("products"),
                        func.count().filter(pp.risk_band == "High").label("high"),
                        func.count().filter(pp.risk_band == "Medium").label("medium"),
                        func.count().filter(pp.risk_band == "Low").label("low"),
                        func.avg(pp.probability).label("mean_probability"),
                        func.avg(case((per.discontinued.is_(True), 1.0), (per.discontinued.is_(False), 0.0)))
                        .label("actual_rate"))
                 .select_from(pp)
                 .join(p, p.product_key == pp.product_key)
                 .join(per, and_(per.edition_number == pp.edition_number, per.product_key == pp.product_key))
                 .where(current).group_by(key_column))
        query = query.order_by(func.count().filter(pp.risk_band == "High").desc() if order_by_high else key_column)
        if limit:
            query = query.limit(limit)
        return [{**dict(r), "high_share": r.high / r.products if r.products else 0.0,
                 "mean_probability": float(r.mean_probability or 0),
                 "actual_rate": float(r.actual_rate) if r.actual_rate is not None else None}
                for r in session.execute(query).mappings()]

    production = session.scalar(select(ModelVersion).where(ModelVersion.stage == "production"))
    monitoring = None
    if production is not None and edition is not None:
        monitoring = session.scalar(select(ModelMonitoringRun).where(
            ModelMonitoringRun.model_version_id == production.id, ModelMonitoringRun.edition_number == edition,
            ModelMonitoringRun.status == "succeeded").order_by(ModelMonitoringRun.started_at.desc()).limit(1))
    return {
        "edition_number": edition,
        "edition_label_status": edition_row.label_status if edition_row else None,
        "total_products": int(total_products), "total_editions": int(total_editions),
        "products_in_edition": int(in_edition), "model_flagged": int(counts[0]), "reviews_open": int(reviews_open),
        "risk": {"high": int(counts[0]), "medium": int(counts[1]), "low": int(counts[2]), "total": int(counts[3])},
        "mean_probability": float(counts[4]) if counts[4] is not None else None,
        "trend": trend, "probability_histogram": histogram,
        "departments": segments(p.hierarchy_level2),
        "suppliers": segments(p.supplier_id, limit=12, order_by_high=True),
        "model_health": {
            "model_version": production.version if production else None,
            "algorithm": production.algorithm if production else None,
            "calibration_method": production.calibration_method if production else None,
            "stage": production.stage if production else None,
            "last_monitoring_at": monitoring.finished_at if monitoring else None,
            "alert_level": monitoring.alert_level if monitoring else None,
            "alerts": len(monitoring.alerts) if monitoring else 0,
            "prediction_psi": monitoring.prediction_psi if monitoring else None,
            "labels_available": monitoring.labels_available if monitoring else None,
        },
    }
