"""One approved draft with a PostgreSQL outbox; uncertainty never authorizes another POST."""

import hashlib
from datetime import UTC, datetime
from typing import Literal
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import Field
from sqlalchemy import text

from app.applications.domain import digest
from app.integrations.gmail_draft_only import DraftOnlyGmail, mime_bytes, verify_resource
from app.matching.schemas import StrictModel
from app.models import (
    CommunicationEvent,
    CommunicationOutbox,
    Outreach,
    OutreachCampaign,
    RecruiterContact,
)
from app.outreach.domain import CommunicationError
from app.outreach.draft_preparation import package_hash, verify_attachment_bytes


class DraftApproval(StrictModel):
    operation: Literal["create_one_reviewed_gmail_draft"]
    account: str
    recipient: str
    package_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    attachment_filename: str
    owner: Literal["careerpilot"] = "careerpilot"
    max_drafts: Literal[1] = 1
    approved: Literal[True]
    sending_authorized: Literal[False] = False
    starts_at: datetime
    expires_at: datetime

    def check(self, now=None):
        now = now or datetime.now(UTC)
        if (
            self.starts_at.tzinfo is None
            or self.expires_at.tzinfo is None
            or not self.starts_at <= now < self.expires_at
        ):
            raise CommunicationError("draft_approval_expired_or_invalid")

    def bind(self, proposal, attachment):
        self.check()
        if (
            self.account != proposal.sender
            or self.recipient != proposal.recipient
            or self.package_sha256 != package_hash(proposal)
            or self.attachment_filename != proposal.attachment.filename
        ):
            raise CommunicationError("draft_package_approval_mismatch")
        verify_attachment_bytes(proposal, attachment)


def isolated(session):
    url = session.get_bind().url
    if (
        url.database not in {"careerpilot_test", "careerpilot_gmail_review"}
        or url.host not in {"localhost", "127.0.0.1"}
        or url.get_backend_name() != "postgresql"
    ):
        raise CommunicationError("isolated_draft_database_required")


def lock(session, key):
    isolated(session)
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key})


def operation_key(account):
    # Fixed milestone + account: changing package/recipient cannot create a second trial draft.
    return digest({"milestone": "phase4_5_one_gmail_draft", "account": account.casefold()})


def snapshot(row):
    return {"status": row.status, "payload": dict(row.payload), "receipt": row.receipt}


def reserve(sessions, proposal, approval, raw):
    key = operation_key(approval.account)
    now = datetime.now(UTC)
    binding = {
        "package_hash": package_hash(proposal),
        "approval_hash": digest(approval.model_dump(mode="json")),
        "mime_sha256": hashlib.sha256(raw).hexdigest(),
    }
    with sessions.begin() as s:
        lock(s, key)
        previous = s.get(CommunicationOutbox, key)
        if previous:
            item = s.get(Outreach, previous.outreach_id)
            if item is None or item.owner != "careerpilot":
                raise CommunicationError("draft_owner_mismatch")
            if (
                previous.payload != binding
                or previous.kind != "draft"
                or previous.account != digest(approval.account.casefold())
            ):
                raise CommunicationError("draft_operation_binding_conflict")
            return key, False, snapshot(previous)
        campaign = "draft-review-" + key
        contact_id = str(uuid5(NAMESPACE_URL, "contact:" + key))
        outreach_id = str(uuid5(NAMESPACE_URL, "outreach:" + key))
        s.add(
            OutreachCampaign(
                id=campaign, policy={"mode": "controlled_draft_only", "sending_authorized": False}
            )
        )
        s.add(
            RecruiterContact(
                id=contact_id,
                email=digest(proposal.recipient) + "@draft.invalid",
                company_key=digest(proposal.company_domain),
                details={"public_contact_reviewed": True},
                verified=True,
                opted_out=False,
                discovered_at=now,
            )
        )
        s.flush()
        s.add(
            Outreach(
                id=outreach_id,
                campaign_id=campaign,
                candidate_ref=digest(approval.account),
                contact_id=contact_id,
                company_key=digest(proposal.company_domain),
                owner="careerpilot",
                status="draft_prepared",
                version=1,
                content={"package_hash": binding["package_hash"]},
                approved_hash=binding["package_hash"],
                created_at=now,
                updated_at=now,
            )
        )
        s.flush()
        row = CommunicationOutbox(
            id=key,
            outreach_id=outreach_id,
            kind="draft",
            status="dispatching",
            account=digest(approval.account.casefold()),
            recipient=digest(proposal.recipient),
            local_day=now.date().isoformat(),
            payload=binding,
            created_at=now,
            dispatched_at=now,
        )
        s.add(row)
        s.add(
            CommunicationEvent(
                id=str(uuid4()),
                outreach_id=outreach_id,
                fingerprint=digest(binding),
                details={"state": "dispatching", "mode": "controlled_draft_only"},
                occurred_at=now,
            )
        )
        s.flush()
        return key, True, snapshot(row)


def persist(sessions, key, status, receipt=None):
    with sessions.begin() as s:
        lock(s, key)
        row = s.get(CommunicationOutbox, key)
        if row.status == status and (receipt is None or row.receipt == receipt):
            return
        if row.status == "verified" and status in {"uncertain", "created"}:
            return  # A concurrent slow worker must not regress a verified operation.
        row.status = status
        if receipt is not None:
            row.receipt = receipt
        row.error = (
            None
            if status == "verified"
            else "draft_needs_reconciliation"
            if status in {"uncertain", "conflict"}
            else None
        )
        s.add(
            CommunicationEvent(
                id=str(uuid4()),
                outreach_id=row.outreach_id,
                fingerprint=digest({"state": status, "receipt": row.receipt}),
                details={"state": status},
                occurred_at=datetime.now(UTC),
            )
        )
        if status == "verified":
            item = s.get(Outreach, row.outreach_id)
            item.draft_id = receipt["draft_id"]
            item.message_id = receipt["message_id"]


def run(sessions, proposal, attachment, approval, adapter):
    if type(adapter) is not DraftOnlyGmail:
        raise CommunicationError("draft_only_adapter_required")
    approval.bind(proposal, attachment)
    marker = "<careerpilot-" + operation_key(approval.account) + "@careerpilot.invalid>"
    raw = mime_bytes(proposal, attachment, marker)
    key, first, state = reserve(sessions, proposal, approval, raw)
    receipt = state["receipt"]
    if first:
        try:
            approval.check()
            created = adapter.create(raw)
            receipt = {"draft_id": created["id"], "message_id": created["message"]["id"]}
            persist(sessions, key, "created", receipt)
        except Exception:
            persist(sessions, key, "uncertain")
            raise CommunicationError("draft_creation_uncertain_no_retry") from None
    # A replay only reads the recorded ID or searches this exact operation marker.
    if not receipt:
        approval.check()
        found = adapter.find_exact_marker(marker)
        drafts = found.get("drafts", [])
        if found.get("nextPageToken") or len(drafts) != 1:
            persist(
                sessions,
                key,
                "conflict" if len(drafts) > 1 or found.get("nextPageToken") else "uncertain",
            )
            raise CommunicationError("draft_uncertain_no_unique_match_no_retry")
        receipt = {"draft_id": drafts[0]["id"], "message_id": drafts[0]["message"]["id"]}
        persist(sessions, key, "created", receipt)
    try:
        approval.check()
        resource = adapter.get(receipt["draft_id"])
        verified = verify_resource(
            resource, proposal, marker, receipt["draft_id"], receipt["message_id"]
        )
        if (
            receipt.get("rfc_message_id_sha256") is not None
            and receipt["rfc_message_id_sha256"] != verified["rfc_message_id_sha256"]
        ):
            raise CommunicationError("draft_transport_identity_changed")
    except Exception:
        persist(sessions, key, "conflict", receipt)
        raise CommunicationError("draft_readback_needs_review_no_retry") from None
    verified["approval_hash"] = digest(approval.model_dump(mode="json"))
    persist(sessions, key, "verified", verified)
    return {
        **verified,
        "replay": not first,
        "create_requests_this_run": 1 if first else 0,
        "sending_enabled": False,
    }
