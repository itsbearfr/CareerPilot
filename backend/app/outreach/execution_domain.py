"""Exact, expiring approvals for an attended executor; no network or credential access."""

import hashlib
import re
from datetime import UTC, date, datetime, timedelta
from email import policy
from email.message import EmailMessage
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_serializer, model_validator

from app.applications.domain import digest
from app.matching.schemas import StrictModel
from app.outreach.domain import CommunicationError

IST = ZoneInfo("Asia/Kolkata")
SHA = r"^[a-f0-9]{64}$"
ID = r"^[A-Za-z0-9_-]{1,128}$"


def utcnow():
    return datetime.now(UTC)


def require(condition, code):
    if not condition:
        raise CommunicationError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Asset(StrictModel):
    filename: str = Field(pattern=r"^[A-Za-z0-9_-]+\.pdf$")
    sha256: str = Field(pattern=SHA)
    size_bytes: int = Field(gt=0, le=5_000_000)


class MessagePackage(StrictModel):
    account: str
    recipient: str
    company_domain: str = Field(pattern=r"^[a-z0-9.-]+\.[a-z]{2,}$")
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    cc: list[str] = Field(default_factory=list, max_length=0)
    bcc: list[str] = Field(default_factory=list, max_length=0)
    attachments: list[Asset] = Field(default_factory=list, max_length=1)
    mode: Literal["message", "existing_draft"] = "message"
    draft_id: str | None = Field(default=None, pattern=ID)
    source_review_hash: str = Field(pattern=SHA)
    reply: dict | None = None

    @model_serializer(mode="wrap")
    def preserve_original_package(self, handler):
        result = handler(self)
        # Existing approved packages and Gmail receipts retain their exact hashes.
        if self.reply is None:
            result.pop("reply", None)
        return result

    @field_validator("account", "recipient")
    @classmethod
    def address(cls, value):
        if not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value
        ):
            raise ValueError("single_address_required")
        return value

    @field_validator("subject")
    @classmethod
    def safe_subject(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("unsafe_subject")
        return value

    @field_validator("body")
    @classmethod
    def body_newlines(cls, value):
        if "\r" in value or "\x00" in value:
            raise ValueError("body_requires_lf_without_nul")
        return value

    @model_validator(mode="after")
    def consistent(self):
        if self.recipient.rsplit("@", 1)[1].casefold() != self.company_domain:
            raise ValueError("recipient_company_mismatch")
        if (self.mode == "existing_draft") != (self.draft_id is not None):
            raise ValueError("draft_identity_required")
        if self.reply is not None:
            if set(self.reply) != {"parent_operation_id", "sequence", "thread_id"} or not (
                re.fullmatch(ID, self.reply.get("parent_operation_id", ""))
                and type(self.reply.get("sequence")) is int
                and self.reply["sequence"] in {1, 2}
                and re.fullmatch(ID, self.reply.get("thread_id", ""))
            ):
                raise ValueError("invalid_followup_binding")
        return self

    def fingerprint(self):
        return digest(self.model_dump(mode="json"))

    def content_hash(self):
        return digest(
            {
                "to": self.recipient,
                "subject": self.subject,
                "body": self.body,
                "cc": self.cc,
                "bcc": self.bcc,
                "attachments": [x.model_dump() for x in self.attachments],
            }
        )


def mime(package, operation_id, assets=None):
    require(bool(re.fullmatch(ID, operation_id)), "invalid_operation_id")
    assets = assets or {}
    require(set(assets) == {x.filename for x in package.attachments}, "attachment_set_mismatch")
    message = EmailMessage(policy=policy.SMTP)
    message["From"], message["To"] = package.account, package.recipient
    message["Subject"] = package.subject
    message["Message-ID"] = f"<careerpilot-{digest(operation_id)}@careerpilot.invalid>"
    if package.reply:
        original = (
            f"<careerpilot-{digest(package.reply['parent_operation_id'])}@careerpilot.invalid>"
        )
        message["In-Reply-To"] = original
        message["References"] = original
    message["X-CareerPilot-Package-SHA256"] = package.fingerprint()
    message["X-CareerPilot-Operation-ID"] = operation_id
    message.set_content(package.body, charset="utf-8", cte="base64")
    for asset in package.attachments:
        data = assets[asset.filename]
        require(
            len(data) == asset.size_bytes
            and sha(data) == asset.sha256
            and data.startswith(b"%PDF-"),
            "attachment_integrity_mismatch",
        )
        message.add_attachment(data, maintype="application", subtype="pdf", filename=asset.filename)
    if package.attachments:
        message.set_boundary("careerpilot-" + package.fingerprint())
    return message.as_bytes()


class Baseline(StrictModel):
    account: str
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    unenumerated_upper_bound: int | None = Field(default=None, ge=0, le=100000, strict=True)
    exclusive_execution_verified: bool = False
    coverage_evidence: str = Field(pattern=SHA)
    containment_evidence: str = Field(pattern=SHA)
    captured_at: datetime
    expires_at: datetime

    @field_validator("day")
    @classmethod
    def valid_day(cls, value):
        date.fromisoformat(value)
        return value

    def fingerprint(self):
        return digest(self.model_dump(mode="json"))

    def check(self, now):
        require(
            self.captured_at.tzinfo is not None and self.expires_at.tzinfo is not None,
            "baseline_timezone_required",
        )
        require(
            self.captured_at <= now < self.expires_at
            and self.expires_at - self.captured_at <= timedelta(minutes=30),
            "baseline_expired",
        )
        require(self.day == now.astimezone(IST).date().isoformat(), "baseline_day_expired")
        require(self.unenumerated_upper_bound is not None, "unknown_campaign_capacity")
        require(self.exclusive_execution_verified, "exclusive_execution_unverified")


class SendApproval(StrictModel):
    action: Literal["send_one_controlled_outreach"]
    approved: Literal[True]
    owner: Literal["careerpilot"]
    account: str
    operation_id: str = Field(pattern=ID)
    campaign_id: str = Field(pattern=ID)
    package_sha256: str = Field(pattern=SHA)
    raw_sha256: str = Field(pattern=SHA)
    baseline_sha256: str = Field(pattern=SHA)
    contact_clearance_sha256: str = Field(pattern=SHA)
    cutover_approval_sha256: str = Field(pattern=SHA)
    max_sends: Literal[1] = 1
    starts_at: datetime
    expires_at: datetime
    campaign_authority: dict | None = None

    def check(self, now=None):
        now = now or utcnow()
        require(
            self.starts_at.tzinfo is not None and self.expires_at.tzinfo is not None,
            "approval_timezone_required",
        )
        require(
            self.starts_at <= now < self.expires_at
            and self.expires_at - self.starts_at <= timedelta(minutes=30),
            "approval_expired",
        )
        require(
            now.astimezone(IST).weekday() < 5
            or (self.campaign_authority or {}).get("weekday_only") is False,
            "outreach_weekday_required",
        )
        require(
            self.starts_at.astimezone(IST).date() == now.astimezone(IST).date(),
            "approval_day_expired",
        )

    def bind(self, package, raw, now=None):
        self.check(now)
        require(
            not package.reply or self.campaign_authority is not None, "followup_campaign_required"
        )
        require(
            self.account == package.account
            and self.package_sha256 == package.fingerprint()
            and self.raw_sha256 == sha(raw),
            "exact_package_approval_mismatch",
        )
        require(package.mode == "message", "existing_draft_execution_deferred")
        if package.attachments:
            require(
                self.campaign_authority is not None
                and self.campaign_authority.get("attachment_hashes")
                == [asset.sha256 for asset in package.attachments],
                "explicit_campaign_attachment_authority_required",
            )


class LegacyAttempt(StrictModel):
    identity: str = Field(pattern=ID)
    account: str
    recipient: str
    company_domain: str
    state: Literal["accepted", "pending", "uncertain", "cancelled"]
    original_day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    accepted_day: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    message_id: str | None = Field(default=None, pattern=ID)
    evidence_sha256: str = Field(pattern=SHA)
    delivery: Literal["unknown", "delayed", "delivered", "bounced", "replied"] = "unknown"

    @field_validator("original_day", "accepted_day")
    @classmethod
    def valid_day(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value

    @field_validator("account", "recipient")
    @classmethod
    def valid_address(cls, value):
        return MessagePackage.address(value)

    @model_validator(mode="after")
    def acceptance_evidence(self):
        if self.state == "accepted" and (not self.message_id or not self.accepted_day):
            raise ValueError("accepted_identity_and_day_required")
        if self.state != "accepted" and (self.message_id or self.accepted_day):
            raise ValueError("nonaccepted_provider_identity")
        return self
