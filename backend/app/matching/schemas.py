from datetime import date, datetime
from typing import Generic, Literal, TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")
Status = Literal["eligible", "ineligible", "uncertain"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Evidence(StrictModel):
    document_id: str
    snapshot_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    quote: str = Field(min_length=1, max_length=3000)


class Fact(StrictModel, Generic[T]):
    value: T | None = None
    status: Literal["verified", "unknown", "conflicted"] = "unknown"
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def verified_requires_evidence(self):
        if self.status == "verified" and (self.value is None or not self.evidence):
            raise ValueError("Verified facts require a value and source evidence")
        if self.status != "verified" and self.value is not None:
            raise ValueError("Unknown/conflicted facts must not carry an actionable value")
        return self

    def known(self) -> T | None:
        return self.value if self.status == "verified" else None


class Availability(StrictModel):
    start: Fact[date] = Field(default_factory=Fact)
    end: Fact[date] = Field(default_factory=Fact)
    max_hours_per_week: Fact[float] = Field(default_factory=Fact)
    max_hours_per_day: Fact[float] = Field(default_factory=Fact)
    duration_months: Fact[int] = Field(default_factory=Fact)


class CandidateProfile(StrictModel):
    schema_version: Literal[1] = 1
    candidate_ref: str = Field(min_length=1, max_length=100)
    full_name: Fact[str] = Field(default_factory=Fact)
    contact_email: Fact[str] = Field(default_factory=Fact)
    degree: Fact[str] = Field(default_factory=Fact)
    graduation_year: Fact[int] = Field(default_factory=Fact)
    residence_country: Fact[str] = Field(default_factory=Fact)
    authorized_countries: Fact[list[str]] = Field(default_factory=Fact)
    onsite_countries: Fact[list[str]] = Field(default_factory=Fact)
    skills: Fact[list[str]] = Field(default_factory=Fact)
    projects: list[Fact[str]] = Field(default_factory=list)
    availability: dict[str, Availability] = Field(default_factory=dict)


class ApprovedAnswer(StrictModel):
    question: str
    category: Literal["fact", "adaptable", "personal_confirmation"]
    answer: Fact[str] = Field(default_factory=Fact)

    @model_validator(mode="after")
    def confirmation_is_not_an_answer(self):
        if self.category == "personal_confirmation" and self.answer.known() is not None:
            raise ValueError("Personal confirmations cannot be pre-authorized answers")
        return self


class Campaign(StrictModel):
    schema_version: Literal[1] = 1
    campaign_id: str
    track: str
    timezone: str = "Asia/Kolkata"
    domains: list[str] = Field(min_length=1)
    paid_only: bool = True
    submission_owner: Literal["bear"] = "bear"
    mode: Literal["read_only"] = "read_only"
    weights: dict[str, int] = Field(
        default_factory=lambda: {
            "skills": 30,
            "domain": 25,
            "education": 20,
            "availability": 15,
            "growth": 10,
        }
    )

    @model_validator(mode="after")
    def validate_weights(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("A valid IANA campaign timezone is required") from None
        if set(self.weights) != {"skills", "domain", "education", "availability", "growth"}:
            raise ValueError("All five scoring dimensions are required")
        if any(v < 0 for v in self.weights.values()) or sum(self.weights.values()) != 100:
            raise ValueError("Nonnegative scoring weights must total 100")
        return self


class JobRequirements(StrictModel):
    job_ref: str
    description: str = Field(min_length=1, max_length=30000)
    # Reviewed means a human checked these typed constraints against the listing.
    # A model output or a discovery result must never set this flag automatically.
    requirements_reviewed: bool = False
    unresolved_requirements: list[str] = Field(default_factory=list)
    evidence: dict[str, str] = Field(default_factory=dict)
    is_internship: bool | None = None
    domain: str | None = None
    paid: bool | None = None
    is_open: bool | None = None
    deadline: date | None = None
    work_mode: Literal["remote", "onsite", "hybrid"] | None = None
    work_country: str | None = None
    remote_countries: list[str] | None = None
    remote_worldwide: bool = False
    requires_existing_work_authorization: bool | None = None
    degrees: list[str] | None = None
    graduation_years: list[int] | None = None
    start: date | None = None
    end: date | None = None
    hours_per_week: float | None = Field(default=None, gt=0, le=168)
    hours_per_day: float | None = Field(default=None, gt=0, le=24)
    duration_months: int | None = Field(default=None, gt=0, le=24)
    mandatory_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    growth_evidence: str | None = None

    @model_validator(mode="after")
    def evidence_must_be_from_listing(self):
        for quote in self.evidence.values():
            if not quote.strip() or quote not in self.description:
                raise ValueError("Requirement evidence must quote the supplied listing")
        if self.growth_evidence and self.growth_evidence not in self.description:
            raise ValueError("Growth evidence must quote the supplied listing")
        if self.start and self.end and self.start > self.end:
            raise ValueError("Job date interval is invalid")
        return self


class MatchRequest(StrictModel):
    candidate: CandidateProfile
    campaign: Campaign
    job: JobRequirements
    as_of: date
    duplicate_known: bool | None = None


class Check(StrictModel):
    name: str
    outcome: Literal["pass", "fail", "unknown"]
    reason: str


class ModelAssessment(StrictModel):
    eligibility: Status
    technical_alignment: int = Field(ge=0, le=100)
    relevant_projects: list[str]
    missing_qualifications: list[str]
    mandatory_requirements: list[str]
    preferred_requirements: list[str]
    evidence: list[str] = Field(min_length=1)
    recommended_next_action: Literal["review", "skip", "prepare_for_review"]


class MatchResult(StrictModel):
    eligibility: Status
    checks: list[Check]
    score: int | None
    score_breakdown: dict[str, int]
    missing_skills: list[str]
    next_action: Literal["review", "skip", "prepare_for_review"]
    advisory_model: ModelAssessment | None = None
    model_error: str | None = None
    mode: Literal["read_only"] = "read_only"
    submission_owner: Literal["bear"] = "bear"
    evaluated_at: datetime
