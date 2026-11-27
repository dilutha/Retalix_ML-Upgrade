from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import Field, field_validator

from .common import ReviewDecision, ReviewStatus, RiskBand, Schema


class ReviewCreate(Schema):
    edition_number: int = Field(gt=0)
    product_key: int = Field(gt=0)
    assigned_to: UUID | None = None
    due_date: date | None = None
    comment: str | None = Field(None, max_length=4000)


class BulkReviewCreate(Schema):
    edition_number: int = Field(gt=0)
    risk_band: RiskBand = "High"
    limit: int = Field(50, ge=1, le=500)
    assigned_to: UUID | None = None
    due_date: date | None = None


class BulkReviewResult(Schema):
    created: int


class ReviewUpdate(Schema):
    status: ReviewStatus | None = None
    decision: ReviewDecision | None = None
    override_reason: str | None = Field(None, max_length=4000)
    decision_note: str | None = Field(None, max_length=4000)
    assigned_to: UUID | None = None
    unassign: bool = False
    due_date: date | None = None

    @field_validator("override_reason", "decision_note")
    @classmethod
    def _strip(cls, value):
        return value.strip() or None if isinstance(value, str) else value


class CommentCreate(Schema):
    comment: str = Field(min_length=1, max_length=4000)


class ReviewOut(Schema):
    id: UUID
    edition_number: int
    product_key: int
    supplier_id: int | None = None
    hierarchy_level2: int | None = None
    prediction_id: int
    model_probability: float
    model_risk_band: RiskBand
    model_flagged: bool
    model_version: str
    status: ReviewStatus
    decision: ReviewDecision | None
    is_override: bool
    override_reason: str | None
    decision_note: str | None
    assigned_to: UUID | None
    assignee_name: str | None = None
    created_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    due_date: date | None
    created_at: datetime
    updated_at: datetime
    actual_outcome: bool | None = None


class ReviewHistoryOut(Schema):
    id: int
    event_type: str
    from_status: ReviewStatus | None
    to_status: ReviewStatus | None
    decision: ReviewDecision | None
    is_override: bool | None
    assigned_to: UUID | None
    comment: str | None
    actor_id: UUID | None
    actor_name: str | None = None
    created_at: datetime


class AssigneeOut(Schema):
    id: UUID
    email: str
    full_name: str | None
    role: str


class ReviewSummaryOut(Schema):
    edition_number: int | None
    pending: int
    in_review: int
    reviewed: int
    escalated: int
    overrides: int
    high_risk_unreviewed: int
