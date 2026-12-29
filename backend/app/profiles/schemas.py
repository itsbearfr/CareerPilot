"""Bounded inputs are separate from server-owned provenance and confirmation state."""

import re
from datetime import UTC, date
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Instant = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", hide_input_in_errors=True, allow_inf_nan=False, str_strip_whitespace=True
    )


def clean(value):
    if "\0" in value or not value.strip():
        raise ValueError("text_required")
    value.encode("utf-8")
    return value


def timezone(value):
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("unknown_timezone") from None
    return value


def link(value):
    p = urlsplit(value)
    if (
        p.scheme != "https"
        or not p.hostname
        or p.username is not None
        or p.port not in {None, 443}
        or "\\" in value
        or re.search(r"\s", value)
    ):
        raise ValueError("https_link_required")
    return value


Short = Annotated[str, StringConstraints(min_length=1, max_length=160), AfterValidator(clean)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=1500), AfterValidator(clean)]
Names = Annotated[list[Short], Field(max_length=40)]
Zone = Annotated[str, Field(max_length=64), AfterValidator(timezone)]
Link = Annotated[Text, AfterValidator(link)]
Mode = Literal["remote", "hybrid", "onsite"]
Step = Literal[
    "start",
    "personal",
    "education",
    "skills",
    "projects",
    "experience",
    "availability",
    "preferences",
    "review",
    "complete",
]
Kind = Literal[
    "full_name",
    "contact_email",
    "residence_country",
    "work_permission",
    "education",
    "graduation_year",
    "skill",
    "project",
    "experience",
    "certification",
    "achievement",
    "github",
    "portfolio",
]


class Project(Model):
    description: Text | None = None
    domain: Short | None = None
    technologies: Names = []
    responsibilities: Text | None = None
    contributions: Text | None = None
    links: list[Link] = Field(default_factory=list, max_length=8)
    github: Link | None = None
    achievements: Names = []
    metrics: Names = []
    supporting_evidence: Text | None = None
    completion: Literal["planned", "in_progress", "completed", "unknown"] = "unknown"

    @model_validator(mode="after")
    def support(self):
        if self.github and urlsplit(self.github).hostname != "github.com":
            raise ValueError("github_reference_required")
        if (self.metrics or self.achievements) and not self.supporting_evidence:
            raise ValueError("project_evidence_required")
        if any(not re.search(r"\d", m) or m not in self.supporting_evidence for m in self.metrics):
            raise ValueError("quoted_metric_required")
        return self


class Claim(Model):
    kind: Kind
    value: Text
    category: Short | None = Field(None, max_length=100)
    proficiency: Short | None = Field(None, max_length=60)
    project: Project | None = None

    @model_validator(mode="after")
    def validate_kind(self):
        if self.kind != "skill" and (self.category or self.proficiency):
            raise ValueError("skill_fields_only")
        if self.kind != "project" and self.project:
            raise ValueError("project_fields_only")
        if self.kind in {"skill", "project"} and len(self.value) > 160:
            raise ValueError("short_name_required")
        if self.kind in {"github", "portfolio"}:
            link(self.value)
            if self.kind == "github" and urlsplit(self.value).hostname != "github.com":
                raise ValueError("github_reference_required")
        if self.kind == "graduation_year" and not re.fullmatch(r"(19|20|21)[0-9]{2}", self.value):
            raise ValueError("invalid_graduation_year")
        if self.kind == "contact_email" and not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", self.value
        ):
            raise ValueError("invalid_email")
        return self


class Fact(Claim):
    id: str
    normalized: str
    status: Literal["proposed", "confirmed", "verified", "rejected", "superseded"]
    source: Literal["user", "extracted", "legacy_verified", "legacy", "demo"]
    reference: str | None = None
    quote: str | None = None
    replaces: str | None = None
    updated_at: Instant


class Window(Model):
    track: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    start: date | None = None
    end: date | None = None
    duration_months: int | None = Field(None, ge=1, le=60, strict=True)
    max_hours_per_week: float | None = Field(None, gt=0, le=168)
    max_hours_per_day: float | None = Field(None, gt=0, le=24)
    work_mode: Mode | None = None
    locations: Names = []
    confirmed: bool = Field(False, strict=True)

    @model_validator(mode="after")
    def dates(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("invalid_window_dates")
        return self


class Preferences(Model):
    target_roles: Names = []
    cities: Names = []
    countries: Names = []
    modes: list[Mode] = Field(default_factory=list, max_length=3)
    relocate: bool | None = None
    excluded_locations: Names = []
    excluded_roles: Names = []
    excluded_companies: Names = []
    geographic_restrictions: Names = []
    preferred_companies: Names = []
    company_types: Names = []
    company_sizes: Names = []
    industries: Names = []
    funding_stages: Names = []
    technologies: Names = []
    duration_months: int | None = Field(None, ge=1, le=60, strict=True)
    joining_date: date | None = None
    weekly_hours: int | None = Field(None, ge=1, le=168, strict=True)
    graduation_year: int | None = Field(None, ge=1900, le=2199, strict=True)
    notice_days: int | None = Field(None, ge=0, le=730, strict=True)
    track: str | None = Field(None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    amount: Decimal | None = Field(None, ge=0, max_digits=15, decimal_places=2)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    period: Literal["hour", "day", "week", "month", "year", "total"] | None = None
    paid_only: bool = False
    unpaid: Literal["include", "exclude", "review"] = "include"
    unknown_pay: Literal["include", "exclude", "review"] = "include"
    required: list[
        Literal["roles", "locations", "modes", "companies", "duration", "technologies"]
    ] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def validate_settings(self):
        if self.amount is not None and not (self.period and self.currency):
            raise ValueError("currency_and_period_required")
        for target, blocked in [
            (self.target_roles, self.excluded_roles),
            (self.preferred_companies, self.excluded_companies),
            (self.cities + self.countries, self.excluded_locations),
        ]:
            if set(map(str.casefold, target)) & set(map(str.casefold, blocked)):
                raise ValueError("conflicting_preferences")
        options = dict(
            roles=self.target_roles,
            locations=self.cities + self.countries,
            modes=self.modes,
            companies=self.preferred_companies,
            duration=self.duration_months,
            technologies=self.technologies,
        )
        if any(not options[key] for key in self.required):
            raise ValueError("required_criterion_empty")
        return self


class New(Model):
    mode: Literal["blank", "resume", "demo"] = "blank"
    timezone: Zone = "UTC"


class Write(Model):
    expected_version: int = Field(ge=1, strict=True)


class Edit(Write):
    claims: list[Claim] = Field(default_factory=list, max_length=40)
    replaces: str | None = Field(None, max_length=36)
    timezone: Zone | None = None


class Decision(Model):
    id: str = Field(max_length=36)
    action: Literal["confirm", "reject"]
    correction: Claim | None = None


class Review(Write):
    decisions: list[Decision] = Field(min_length=1, max_length=200)


class Restore(Write):
    revision: int = Field(ge=1)


class SetPreferences(Write):
    preferences: Preferences


class SetWindows(Write):
    windows: list[Window] = Field(max_length=32)


class Advance(Write):
    step: Step
    confirm: bool = Field(False, strict=True)


class Progress(Model):
    step: Step
    completed: bool
    origin: Literal["blank", "resume", "demo", "legacy"]


class Snapshot(Model):
    timezone: Zone = "UTC"
    facts: list[Fact] = Field(default_factory=list, max_length=300)
    windows: list[Window] = Field(default_factory=list, max_length=32)


class Resume(Model):
    version: int
    sha256: str
    document_id: str
    source: Literal["legacy", "upload"]
    created_at: Instant


class Completeness(Model):
    percent: int
    missing: list[str]
    pending: int


class View(Snapshot):
    version: int
    revision: int
    preference_version: int
    preferences: Preferences
    onboarding: Progress
    completeness: Completeness
    resumes: list[Resume]
    associations: dict[str, list[str]]


class Version(Model):
    revision: int
    reason: str
    created_at: Instant


class Comparison(Model):
    added: list[Fact]
    removed: list[Fact]
    before: Snapshot
    after: Snapshot


class PreferenceVersion(Model):
    version: int
    preferences: Preferences
    created_at: Instant


class Migration(Model):
    state: Literal["empty", "ready", "pending", "conflict", "invalid", "verified"]
    planning_version: int
    source_sha256: str
    counts: dict[str, int]
    integrity: bool = False
    issues: list[str] = []


class ImportRequest(Model):
    apply: bool = Field(False, strict=True)
    source_sha256: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


class Readiness(Model):
    approved_projection: bool
    model_available: bool
    upload_limit: int
    listings: int
    campaign_authorized: bool = False
    gmail_connected: bool = False
    connections: dict[
        str, Literal["disconnected", "unavailable", "expired", "insufficient_scope", "available"]
    ] = Field(default_factory=dict)
