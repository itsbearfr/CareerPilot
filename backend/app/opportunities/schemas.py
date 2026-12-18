"""Typed read queries over existing capabilities, without new compensation semantics."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.opportunities.identity import OpportunityIdentity


class OpportunityQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    view: Literal["product", "workspace", "chat", "fallback", "campaign", "planning"] = "product"
    text: str = Field(default="", max_length=3000)
    company: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=500)
    location: str = Field(default="", max_length=500)
    track: str = Field(default="summer_2027", max_length=100)
    scope: Literal["all", "active", "saved", "dismissed"] = "all"
    work_mode: str = Field(default="", max_length=32)
    stipend: str = Field(default="", max_length=32)
    duration: str = Field(default="", max_length=32)
    eligibility: str = Field(default="", max_length=32)
    min_score: float | None = Field(default=None, allow_inf_nan=False)
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int | None = Field(default=None, ge=1, le=200)


class BrowserQuery(OpportunityQuery):
    view: Literal["product", "workspace"] = "product"
    scope: Literal["all", "active", "saved", "dismissed"] = "active"
    min_score: float | None = Field(default=0, allow_inf_nan=False)
    page_size: int = Field(default=8, ge=1, le=200)
    expected_version: int | None = Field(default=None, ge=1)


@dataclass(frozen=True)
class SavedState:
    saved: frozenset[str] = frozenset()
    dismissed: frozenset[str] = frozenset()

    @classmethod
    def from_data(cls, data: dict):
        return cls(frozenset(data.get("saved", [])), frozenset(data.get("dismissed", [])))


@dataclass(frozen=True)
class QueryResult:
    items: list[dict]
    identities: tuple[OpportunityIdentity, ...]
    total: int
    page: int
    pages: int
