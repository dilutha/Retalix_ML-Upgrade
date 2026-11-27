"""Planner Review Centre.

Human decisions live in planner_reviews; the ML output they relate to is referenced (prediction_id), never
copied or modified. All writes run in the caller's RLS context, and the database writes the history,
audit log and notifications through triggers, so they cannot be bypassed by a client.
"""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status

from ..authentication.dependencies import CurrentUser, Planner, UserDB
from ..core.errors import ConflictError, NotFoundError, UnprocessableError
from ..repositories import predictions as prediction_repo
from ..repositories import reviews as repo
from ..schemas.common import Page, PageParams
from ..schemas.reviews import (
    AssigneeOut,
    BulkReviewCreate,
    BulkReviewResult,
    CommentCreate,
    ReviewCreate,
    ReviewHistoryOut,
    ReviewOut,
    ReviewSummaryOut,
    ReviewUpdate,
)

router = APIRouter(prefix="/reviews", tags=["planner reviews"])


def _found(review: dict | None) -> dict:
    if review is None:
        raise NotFoundError("Review not found.")
    return review


class ReviewQuery(PageParams):
    status: Literal["pending", "in_review", "reviewed", "escalated"] | None = None
    edition: int | None = None
    assigned: str | None = None  # "me", "unassigned" or a user id
    decision: Literal["retain", "discontinue", "monitor"] | None = None
    override: bool | None = None


def _check_assignee(db, assigned_to: uuid.UUID | None) -> None:
    if assigned_to is not None and assigned_to not in {a["id"] for a in repo.assignees(db)}:
        raise UnprocessableError("Reviews can only be assigned to active planners or administrators.")


@router.get("", response_model=Page[ReviewOut], summary="Review queue")
def list_reviews(user: CurrentUser, db: UserDB, q: Annotated[ReviewQuery, Query()]) -> dict:
    assigned_to, unassigned = None, False
    if q.assigned == "me":
        assigned_to = user.user_id
    elif q.assigned == "unassigned":
        unassigned = True
    elif q.assigned:
        try:
            assigned_to = uuid.UUID(q.assigned)
        except ValueError as err:
            raise UnprocessableError("assigned must be 'me', 'unassigned' or a user id.") from err
    items, total = repo.list_reviews(db, status=q.status, edition=q.edition, assigned_to=assigned_to,
                                     unassigned=unassigned, decision=q.decision, override=q.override,
                                     offset=q.offset, limit=q.page_size)
    return {"items": items, "total": total, "page": q.page, "page_size": q.page_size}


@router.get("/summary", response_model=ReviewSummaryOut, summary="Review counts for an edition")
def review_summary(_: CurrentUser, db: UserDB, edition: int | None = None) -> dict:
    return repo.summary(db, edition)


@router.get("/assignees", response_model=list[AssigneeOut], summary="Users who can be assigned reviews")
def list_assignees(_: Planner, db: UserDB) -> list[dict]:
    return repo.assignees(db)


@router.post("", response_model=ReviewOut, status_code=status.HTTP_201_CREATED,
             summary="Open a review for a product-edition (linked to its current ML prediction)")
def create_review(body: ReviewCreate, user: Planner, db: UserDB) -> dict:
    if repo.find_review(db, body.edition_number, body.product_key) is not None:
        raise ConflictError("This product already has a review for this edition.")
    prediction = prediction_repo.current_prediction(db, body.edition_number, body.product_key)
    if prediction is None:
        raise UnprocessableError("This product has no current prediction for the edition, so it cannot be reviewed.")
    _check_assignee(db, body.assigned_to)
    review_id = repo.create_review(db, edition_number=body.edition_number, product_key=body.product_key,
                                   prediction_id=prediction.id, created_by=user.user_id, assigned_to=body.assigned_to,
                                   due_date=body.due_date)
    if body.comment:
        repo.add_comment(db, review_id, user.user_id, body.comment)
    return _found(repo.get_review(db, review_id))


@router.post("/bulk", response_model=BulkReviewResult, status_code=status.HTTP_201_CREATED,
             summary="Queue the highest-risk unreviewed products of an edition")
def bulk_create(body: BulkReviewCreate, user: Planner, db: UserDB) -> BulkReviewResult:
    _check_assignee(db, body.assigned_to)
    created = repo.bulk_create(db, body.edition_number, body.risk_band, body.limit, user.user_id,
                               body.assigned_to, body.due_date)
    return BulkReviewResult(created=created)


@router.get("/{review_id}", response_model=ReviewOut, summary="One review")
def get_review(review_id: uuid.UUID, _: CurrentUser, db: UserDB) -> dict:
    review = repo.get_review(db, review_id)
    if review is None:
        raise NotFoundError("Review not found.")
    return review


@router.patch("/{review_id}", response_model=ReviewOut,
              summary="Change status, assignment or record a decision (overrides require a reason)")
def update_review(review_id: uuid.UUID, body: ReviewUpdate, user: Planner, db: UserDB) -> dict:
    review = repo.get_review_row(db, review_id)
    if review is None:
        raise NotFoundError("Review not found.")
    details = _found(repo.get_review(db, review_id))
    fields = body.model_fields_set
    decision = body.decision if "decision" in fields else review.decision
    new_status = body.status if "status" in fields else review.status
    if new_status == "reviewed" and decision is None:
        raise UnprocessableError("Record a decision before marking the review as reviewed.")
    flagged = details["model_flagged"]
    overriding = (decision == "retain" and flagged) or (decision == "discontinue" and not flagged)
    reason = body.override_reason if "override_reason" in fields else review.override_reason
    if overriding and not reason:
        raise UnprocessableError("This decision differs from the model's flag, so an override reason is required.")

    if "status" in fields and body.status is not None:
        review.status = body.status
    if "decision" in fields:
        review.decision = body.decision
    if "override_reason" in fields or overriding:
        review.override_reason = reason
    if "decision_note" in fields:
        review.decision_note = body.decision_note
    if body.unassign:
        review.assigned_to = None
    elif "assigned_to" in fields and body.assigned_to is not None:
        _check_assignee(db, body.assigned_to)
        review.assigned_to = body.assigned_to
    if "due_date" in fields:
        review.due_date = body.due_date
    db.flush()
    db.expire_all()
    return _found(repo.get_review(db, review_id))


@router.post("/{review_id}/comments", response_model=ReviewHistoryOut, status_code=status.HTTP_201_CREATED,
             summary="Add a comment to a review")
def add_comment(review_id: uuid.UUID, body: CommentCreate, user: Planner, db: UserDB) -> dict:
    if repo.get_review_row(db, review_id) is None:
        raise NotFoundError("Review not found.")
    repo.add_comment(db, review_id, user.user_id, body.comment.strip())
    return repo.history(db, review_id)[-1]


@router.get("/{review_id}/history", response_model=list[ReviewHistoryOut], summary="Full review history")
def review_history(review_id: uuid.UUID, _: CurrentUser, db: UserDB) -> list[dict]:
    if repo.get_review_row(db, review_id) is None:
        raise NotFoundError("Review not found.")
    return repo.history(db, review_id)
