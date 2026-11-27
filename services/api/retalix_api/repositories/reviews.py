"""Planner review queries. Run in the caller's RLS context: the database decides who may write."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Date, and_, func, insert, literal, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Session, aliased

from ..database.models import (
    ModelVersion,
    PlannerReview,
    PlannerReviewHistory,
    Product,
    ProductEditionRecord,
    ProductPrediction,
    Profile,
)

Assignee = aliased(Profile)


def _review_query():
    r, pp = PlannerReview, ProductPrediction
    return (select(r, pp.probability.label("model_probability"), pp.risk_band.label("model_risk_band"),
                   pp.flagged.label("model_flagged"), ModelVersion.version.label("model_version"),
                   Product.supplier_id, Product.hierarchy_level2, Assignee.full_name.label("assignee_full_name"),
                   Assignee.email.label("assignee_email"), ProductEditionRecord.discontinued.label("actual_outcome"))
            .join(pp, pp.id == r.prediction_id)
            .join(ModelVersion, ModelVersion.id == pp.model_version_id)
            .join(Product, Product.product_key == r.product_key)
            .join(ProductEditionRecord, and_(ProductEditionRecord.edition_number == r.edition_number,
                                             ProductEditionRecord.product_key == r.product_key))
            .join(Assignee, Assignee.id == r.assigned_to, isouter=True))


def _to_dict(row) -> dict[str, Any]:
    review: PlannerReview = row[0]
    data = {c.key: getattr(review, c.key) for c in review.__mapper__.column_attrs}
    data.update(model_probability=row.model_probability, model_risk_band=row.model_risk_band,
                model_flagged=row.model_flagged, model_version=row.model_version, supplier_id=row.supplier_id,
                hierarchy_level2=row.hierarchy_level2,
                assignee_name=row.assignee_full_name or row.assignee_email, actual_outcome=row.actual_outcome)
    return data


def list_reviews(session: Session, *, status: str | None, edition: int | None, assigned_to: uuid.UUID | None,
                 unassigned: bool, decision: str | None, override: bool | None, offset: int,
                 limit: int) -> tuple[list[dict[str, Any]], int]:
    r = PlannerReview
    conditions = []
    if status:
        conditions.append(r.status == status)
    if edition is not None:
        conditions.append(r.edition_number == edition)
    if assigned_to is not None:
        conditions.append(r.assigned_to == assigned_to)
    if unassigned:
        conditions.append(r.assigned_to.is_(None))
    if decision:
        conditions.append(r.decision == decision)
    if override is not None:
        conditions.append(r.is_override.is_(override))
    query = _review_query().where(*conditions)
    total = session.scalar(select(func.count()).select_from(r).where(*conditions)) or 0
    rows = session.execute(query.order_by(ProductPrediction.probability.desc(), r.created_at)
                           .offset(offset).limit(limit)).all()
    return [_to_dict(row) for row in rows], int(total)


def get_review(session: Session, review_id: uuid.UUID) -> dict[str, Any] | None:
    row = session.execute(_review_query().where(PlannerReview.id == review_id)).first()
    return _to_dict(row) if row else None


def get_review_row(session: Session, review_id: uuid.UUID) -> PlannerReview | None:
    return session.get(PlannerReview, review_id)


def find_review(session: Session, edition: int, product_key: int) -> PlannerReview | None:
    return session.scalar(select(PlannerReview).where(PlannerReview.edition_number == edition,
                                                      PlannerReview.product_key == product_key))


def create_review(session: Session, **values: Any) -> uuid.UUID:
    """Insert only user-writable columns; decided_by / is_override etc. are set by database triggers."""
    values = {k: v for k, v in values.items() if v is not None}
    return session.execute(insert(PlannerReview).values(**values).returning(PlannerReview.id)).scalar_one()


def bulk_create(session: Session, edition: int, risk_band: str, limit: int, created_by: uuid.UUID,
                assigned_to: uuid.UUID | None, due_date) -> int:
    """Queue the highest-probability products of a band that have no review yet."""
    pp, r = ProductPrediction, PlannerReview
    candidates = (select(pp.edition_number, pp.product_key, pp.id.label("prediction_id"),
                         literal(created_by, UUID(as_uuid=True)).label("created_by"),
                         literal(assigned_to, UUID(as_uuid=True)).label("assigned_to"),
                         literal(due_date, Date()).label("due_date"))
                  .join(r, and_(r.edition_number == pp.edition_number, r.product_key == pp.product_key), isouter=True)
                  .where(pp.edition_number == edition, pp.is_current, pp.risk_band == risk_band, r.id.is_(None))
                  .order_by(pp.probability.desc(), pp.product_key).limit(limit))
    created = session.execute(insert(r).from_select(
        ["edition_number", "product_key", "prediction_id", "created_by", "assigned_to", "due_date"], candidates)
        .returning(r.id)).all()
    return len(created)


def add_comment(session: Session, review_id: uuid.UUID, actor_id: uuid.UUID, comment: str) -> None:
    session.execute(insert(PlannerReviewHistory).values(
        review_id=review_id, event_type="comment", comment=comment, actor_id=actor_id))


def history(session: Session, review_id: uuid.UUID) -> list[dict[str, Any]]:
    actor = aliased(Profile)
    rows = session.execute(select(PlannerReviewHistory, actor.full_name, actor.email)
                           .join(actor, actor.id == PlannerReviewHistory.actor_id, isouter=True)
                           .where(PlannerReviewHistory.review_id == review_id)
                           .order_by(PlannerReviewHistory.created_at, PlannerReviewHistory.id)).all()
    out = []
    for h, name, email in rows:
        data = {c.key: getattr(h, c.key) for c in h.__mapper__.column_attrs}
        data["actor_name"] = name or email
        out.append(data)
    return out


def assignees(session: Session) -> list[dict[str, Any]]:
    """Active planners and administrators (via a SECURITY DEFINER function; see migration 0500)."""
    rows = session.execute(text("select id, email, full_name, role::text as role from public.review_assignees()"))
    return [dict(r) for r in rows.mappings()]


def summary(session: Session, edition: int | None) -> dict[str, Any]:
    r, pp = PlannerReview, ProductPrediction
    scope = [r.edition_number == edition] if edition is not None else []
    counts: dict[str, int] = {status: n for status, n in session.execute(
        select(r.status, func.count()).where(*scope).group_by(r.status)).all()}
    overrides = session.scalar(select(func.count()).select_from(r).where(*scope, r.is_override)) or 0
    unreviewed = 0
    if edition is not None:
        unreviewed = session.scalar(
            select(func.count()).select_from(pp)
            .join(r, and_(r.edition_number == pp.edition_number, r.product_key == pp.product_key), isouter=True)
            .where(pp.edition_number == edition, pp.is_current, pp.risk_band == "High", r.id.is_(None))) or 0
    return {"edition_number": edition, "pending": counts.get("pending", 0), "in_review": counts.get("in_review", 0),
            "reviewed": counts.get("reviewed", 0), "escalated": counts.get("escalated", 0),
            "overrides": int(overrides), "high_risk_unreviewed": int(unreviewed)}
