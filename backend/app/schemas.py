from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class NormalizedJob(BaseModel):
    source: Literal["greenhouse", "lever", "ashby", "freehire", "github_tracker"] = "greenhouse"
    board: str
    external_id: str
    company: str
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    location: str | None = None
    work_mode: str | None = None
    internship_duration: str | None = None
    application_deadline: datetime | None = None
    published_at: datetime | None = None
    application_url: HttpUrl
    is_fixture: bool
    discovered_at: datetime
    # Supplemental provider evidence is persisted in the existing discovery-run JSON.
    # Core job/application identity and deployed SQL columns remain compatible.
    source_metadata: dict = Field(default_factory=dict)


class JobResponse(NormalizedJob):
    model_config = ConfigDict(from_attributes=True)
    source_metadata: dict = Field(default_factory=dict, exclude=True)
    id: int
    last_seen_at: datetime


class DiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(min_length=1, max_length=64)


class DiscoveryResponse(BaseModel):
    run_id: str
    source_id: str
    mode: Literal["fixture", "live"]
    received: int
    inserted: int
    updated: int
    skipped: int
