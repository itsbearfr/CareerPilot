"""Offline Stage 3 review packages. No OAuth, HTTP transport or Gmail write capability."""

import hashlib
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from app.applications.domain import digest
from app.matching.schemas import StrictModel
from app.outreach.domain import CommunicationError

COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"


class ProposedResume(StrictModel):
    family: Literal["ai", "sde"]
    filename: str = Field(pattern=r"^[A-Za-z0-9_-]+\.pdf$")
    status: Literal["awaiting_asset", "review_required", "verified"] = "awaiting_asset"
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    size_bytes: int | None = Field(default=None, gt=0, le=5_000_000)
    findings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def verified_metadata_required(self):
        if self.status == "verified" and (
            self.sha256 is None or self.size_bytes is None or self.findings
        ):
            raise ValueError("verified_attachment_metadata_required")
        return self


class DraftProposal(StrictModel):
    schema_version: Literal[1] = 1
    mode: Literal["preparation_only"] = "preparation_only"
    company: str = Field(min_length=1, max_length=160)
    company_domain: str = Field(pattern=r"^[a-z0-9.-]+\.[a-z]{2,}$")
    recipient: str
    sender: str
    contact_source_url: str
    contact_source_excerpt: str = Field(min_length=1, max_length=500)
    researched_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    opportunity_url: str
    opportunity_status: Literal["summer_dates_unconfirmed", "summer_dates_confirmed"]
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    attachment: ProposedResume
    candidate_facts: list[str] = Field(min_length=1, max_length=20)
    approved_import_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    limitations: list[str] = Field(min_length=1)
    draft_creation_authorized: Literal[False] = False
    sending_authorized: Literal[False] = False

    @field_validator("recipient", "sender")
    @classmethod
    def single_address(cls, value):
        if not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value
        ):
            raise ValueError("one_explicit_address_required")
        return value

    @field_validator("subject")
    @classmethod
    def header_safe(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("unsafe_subject")
        return value

    @model_validator(mode="after")
    def bind_public_contact(self):
        source = urlsplit(self.contact_source_url)
        opportunity = urlsplit(self.opportunity_url)
        if any(
            u.scheme != "https"
            or u.hostname not in {self.company_domain, "www." + self.company_domain}
            or u.username
            or u.port not in {None, 443}
            for u in (source, opportunity)
        ):
            raise ValueError("official_company_source_required")
        addresses = re.findall(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", self.contact_source_excerpt
        )
        if (
            self.recipient.casefold() not in {x.casefold().rstrip(".,;") for x in addresses}
            or self.recipient.rsplit("@", 1)[1].casefold() != self.company_domain
        ):
            raise ValueError("recipient_not_present_in_official_source")
        return self


def package_hash(proposal: DraftProposal):
    """Exact canonical JSON digest, including sender, recipient, body and asset metadata."""
    return digest(proposal.model_dump(mode="json"))


def verify_attachment_bytes(proposal: DraftProposal, content: bytes):
    asset = proposal.attachment
    if (
        asset.status != "verified"
        or len(content) != asset.size_bytes
        or not content.startswith(b"%PDF-")
        or hashlib.sha256(content).hexdigest() != asset.sha256
    ):
        raise CommunicationError("attachment_not_verified_or_changed")
    # PDF parsing/visual/content review must precede setting the verified status.


def execute_external_action(*_args, **_kwargs):
    """This preparation milestone cannot acquire credentials or call any Gmail endpoint."""
    raise CommunicationError("preparation_only_external_actions_disabled")
