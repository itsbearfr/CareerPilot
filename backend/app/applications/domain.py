import hashlib
import json
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, field_validator

from app.matching.schemas import StrictModel


class ApplicationError(Exception):
    """Safe error code; never include raw documents or credentials."""


class Owner(StrEnum):
    BEAR = "bear"
    CAREERPILOT = "careerpilot"
    MANUAL = "manual"


class Status(StrEnum):
    DISCOVERED = "discovered"
    EVALUATING = "evaluating"
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    NEEDS_INFORMATION = "needs_information"
    PREPARED = "prepared"
    APPROVED = "approved"
    PROCESSING = "processing"
    SUBMITTED = "submitted"
    BLOCKED = "blocked"
    FAILED = "failed"
    NEEDS_VERIFICATION = "needs_verification"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    REJECTED = "rejected"
    OFFER = "offer"
    CLOSED = "closed"


# Protected transitions also require their dedicated service command and evidence.
TRANSITIONS = {
    Status.DISCOVERED: {Status.EVALUATING, Status.CLOSED},
    Status.EVALUATING: {
        Status.ELIGIBLE,
        Status.INELIGIBLE,
        Status.NEEDS_INFORMATION,
        Status.BLOCKED,
    },
    Status.ELIGIBLE: {Status.PREPARED, Status.NEEDS_INFORMATION, Status.CLOSED},
    Status.INELIGIBLE: {Status.EVALUATING, Status.CLOSED},
    Status.NEEDS_INFORMATION: {Status.EVALUATING, Status.CLOSED},
    Status.PREPARED: {Status.APPROVED, Status.EVALUATING, Status.CLOSED},
    Status.APPROVED: {Status.PROCESSING, Status.EVALUATING, Status.CLOSED},
    Status.PROCESSING: {Status.SUBMITTED, Status.FAILED, Status.BLOCKED, Status.NEEDS_VERIFICATION},
    Status.FAILED: {Status.EVALUATING, Status.CLOSED},
    Status.BLOCKED: {Status.EVALUATING, Status.CLOSED},
    Status.NEEDS_VERIFICATION: {Status.SUBMITTED, Status.FAILED},
    Status.SUBMITTED: {
        Status.ASSESSMENT,
        Status.INTERVIEW,
        Status.REJECTED,
        Status.OFFER,
        Status.CLOSED,
    },
    Status.ASSESSMENT: {Status.INTERVIEW, Status.REJECTED, Status.OFFER, Status.CLOSED},
    Status.INTERVIEW: {Status.REJECTED, Status.OFFER, Status.CLOSED},
    Status.REJECTED: {Status.CLOSED},
    Status.OFFER: {Status.CLOSED},
    Status.CLOSED: set(),
}


def require_transition(source, target):
    if Status(target) not in TRANSITIONS[Status(source)]:
        raise ApplicationError("invalid_transition")


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def canonical_url(value: str) -> str:
    u = urlsplit(value.strip())
    if u.scheme not in {"https", "http"} or not u.hostname or u.username or u.password:
        raise ValueError("Invalid application URL")
    if not u.hostname.endswith(".invalid"):
        raise ValueError("Sandbox applications require a synthetic .invalid URL")
    # Preserve path case and query parameters: they can distinguish requisitions.
    return urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path.rstrip("/"), u.query, ""))


class NewApplication(StrictModel):
    candidate_ref: str = Field(pattern=r"^sandbox-[a-z0-9_-]{1,80}$")
    campaign_ref: str = Field(min_length=1, max_length=100)
    job_key: str = Field(pattern=r"^sandbox:[A-Za-z0-9:_-]{1,180}$")
    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    application_url: str = Field(max_length=2048)
    owner: Owner = Owner.BEAR
    mode: Literal["sandbox"] = "sandbox"

    @field_validator("application_url")
    @classmethod
    def synthetic_url(cls, value):
        return canonical_url(value)


def require_sandbox(mode="sandbox", real_submission_owner=Owner.BEAR):
    if mode != "sandbox":
        raise ApplicationError("live_operations_disabled")
    if real_submission_owner != Owner.BEAR:
        raise ApplicationError("real_submissions_reserved_for_bear")
