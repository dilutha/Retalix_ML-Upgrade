from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")
RiskBand = Literal["Low", "Medium", "High"]
ReviewStatus = Literal["pending", "in_review", "reviewed", "escalated"]
ReviewDecision = Literal["retain", "discontinue", "monitor"]
Role = Literal["admin", "planner", "analyst", "viewer"]


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(Schema, Generic[T]):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class ErrorDetail(Schema):
    code: str
    message: str
    request_id: str | None = None
    details: list | dict | None = None


class ErrorResponse(Schema):
    error: ErrorDetail


class PageParams(Schema):
    page: int = Field(1, ge=1)
    page_size: int = Field(25, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size
