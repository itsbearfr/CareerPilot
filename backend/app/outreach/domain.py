import hashlib
import re
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.applications.domain import ApplicationError, Owner
from app.matching.schemas import StrictModel


class CommunicationError(ApplicationError):
    pass


class DeliveryUnknown(CommunicationError):
    pass


class DeliveryRejected(CommunicationError):
    pass


class OutreachStatus(StrEnum):
    DISCOVERED = "contact_discovered"
    VERIFIED = "contact_verified"
    DRAFT = "draft_prepared"
    APPROVED = "approved"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "delivery_failed"
    UNCERTAIN = "needs_verification"
    REPLIED = "replied"
    OPTED_OUT = "opted_out"
    CLOSED = "closed"


OUTREACH_TRANSITIONS = {
    "contact_discovered": {"contact_verified", "opted_out", "closed"},
    "contact_verified": {"draft_prepared", "opted_out", "closed"},
    "draft_prepared": {"approved", "needs_verification", "delivery_failed", "opted_out", "closed"},
    "approved": {"sending", "draft_prepared", "opted_out", "closed"},
    "sending": {"sent", "delivery_failed", "needs_verification", "opted_out"},
    "sent": {"replied", "delivery_failed", "opted_out", "closed"},
    "delivery_failed": {"contact_verified", "opted_out", "closed"},
    "needs_verification": {"sent", "draft_prepared", "delivery_failed", "opted_out"},
    "replied": {"opted_out", "closed"},
    "opted_out": {"closed"},
    "closed": set(),
}


def transition(old, new):
    if new not in OUTREACH_TRANSITIONS[old]:
        raise CommunicationError("invalid_outreach_transition")


def sandbox_email(value):
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.invalid", value):
        raise ValueError("Synthetic .invalid email required")
    return value.casefold()


class ContactInput(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    company_key: str = Field(pattern=r"^sandbox-[a-z0-9_-]+$")
    role: str = Field(min_length=1, max_length=160)
    email: str
    source_url: str
    source_text: str = Field(min_length=1, max_length=20000)
    public_professional: bool = False
    channel: Literal["hiring", "recruitment", "internship", "private", "reference"]
    discovered_at: datetime

    @field_validator("email")
    @classmethod
    def email_is_synthetic(cls, value):
        return sandbox_email(value)

    @field_validator("source_url")
    @classmethod
    def source_is_synthetic(cls, value):
        u = urlsplit(value)
        if (
            u.scheme != "https"
            or not u.hostname
            or not u.hostname.endswith(".invalid")
            or u.username
        ):
            raise ValueError("Synthetic public source required")
        return value


class ContactProvider(Protocol):
    def discover(self, company_key: str) -> list[ContactInput]: ...


def verify_contact(contact: ContactInput, excluded_domains=(), excluded_emails=()):
    email = contact.email
    domain = email.rsplit("@", 1)[1]
    addresses = {
        e.casefold().rstrip(".,;")
        for e in re.findall(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", contact.source_text)
    }
    host = urlsplit(contact.source_url).hostname
    if (
        not contact.public_professional
        or contact.channel in {"private", "reference"}
        or email not in addresses
        or host not in {domain, "www." + domain}
        or domain in excluded_domains
        or email in excluded_emails
    ):
        raise CommunicationError("contact_unverified_or_excluded")
    return hashlib.sha256(contact.source_text.encode()).hexdigest()


class CampaignPolicy(StrictModel):
    id: str = Field(pattern=r"^sandbox-[a-z0-9_-]+$")
    account: str = "candidate@careerpilot.invalid"
    candidate_ref: str = Field(pattern=r"^sandbox-[a-z0-9_-]+$")
    owner: Owner = Owner.CAREERPILOT
    starts_at: datetime
    expires_at: datetime
    timezone: str = "Asia/Kolkata"
    daily_limit: int = Field(default=2, ge=1, le=100)
    allow_mock_send: bool = False
    mode: Literal["sandbox"] = "sandbox"
    authorization_ref: str = Field(pattern=r"^sandbox-[a-z0-9_-]+$")

    @field_validator("account")
    @classmethod
    def synthetic_account(cls, value):
        return sandbox_email(value)

    @model_validator(mode="after")
    def valid_window(self):
        ZoneInfo(self.timezone)
        if (
            self.starts_at.tzinfo is None
            or self.expires_at.tzinfo is None
            or self.starts_at >= self.expires_at
        ):
            raise ValueError("Explicit timezone and valid campaign window required")
        return self


class Attachment(StrictModel):
    filename: str = Field(pattern=r"^[A-Za-z0-9_-]+\.pdf$")
    version: str
    family: Literal["sde", "ai"]
    content: str = Field(min_length=1, max_length=200000)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved: bool = False
    approval_ref: str = Field(pattern=r"^sandbox-[a-z0-9_-]+$")

    @model_validator(mode="after")
    def validate_artifact(self):
        if (
            not self.content.startswith("SYNTHETIC RESUME ")
            or hashlib.sha256(self.content.encode()).hexdigest() != self.sha256
        ):
            raise ValueError("Approved synthetic attachment bytes/hash required")
        return self
