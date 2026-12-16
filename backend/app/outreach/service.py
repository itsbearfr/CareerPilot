"""Authoritative communication ledger. Caller supplies transactions for commands.

Dispatch commits an intent BEFORE touching the mock provider. A crashed dispatch
is never automatically replayed, because Gmail does not offer a send idempotency key.
"""

from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.applications.domain import digest
from app.integrations.gmail_sandbox import GmailAdapter, MockGmailTransport, mime_message, raw_hash
from app.models import (
    CommunicationEvent,
    CommunicationOutbox,
    Outreach,
    OutreachCampaign,
    RecruiterContact,
)
from app.outreach.domain import (
    CampaignPolicy,
    CommunicationError,
    ContactInput,
    DeliveryRejected,
    transition,
    verify_contact,
)
from app.outreach.generation import MessageContent


def lock(session, key):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def view(row):
    return {
        "outreach_id": row.id,
        "status": row.status,
        "version": row.version,
        "owner": row.owner,
        "content_hash": (row.content or {}).get("content_hash"),
        "draft_id": row.draft_id,
        "message_id": row.message_id,
        "thread_id": row.thread_id,
        "blocker": row.blocker,
    }


def record(session, row, event_id, fingerprint, action, actor, now, old):
    row.updated_at = now
    result = view(row)
    session.add(
        CommunicationEvent(
            id=event_id,
            outreach_id=row.id,
            fingerprint=fingerprint,
            details={
                "action": action,
                "actor": actor,
                "from": old,
                "to": row.status,
                "result": result,
            },
            occurred_at=now,
        )
    )
    session.flush()
    return result


def move(row, target):
    transition(row.status, target)
    row.status = target
    row.version += 1


def discover(session, contact: ContactInput, policy: CampaignPolicy, now):
    lock(session, "contact:" + contact.email)
    lock(session, "candidate:" + policy.candidate_ref)
    campaign = session.get(OutreachCampaign, policy.id)
    if campaign and campaign.policy != policy.model_dump(mode="json"):
        raise CommunicationError("campaign_configuration_conflict")
    if not campaign:
        session.add(OutreachCampaign(id=policy.id, policy=policy.model_dump(mode="json")))
        session.flush()
    c = session.scalar(select(RecruiterContact).where(RecruiterContact.email == contact.email))
    if c and c.company_key != contact.company_key:
        raise CommunicationError("contact_company_conflict")
    if not c:
        c = RecruiterContact(
            id=str(uuid4()),
            email=contact.email,
            company_key=contact.company_key,
            details=contact.model_dump(mode="json"),
            verified=False,
            opted_out=False,
            discovered_at=contact.discovered_at,
        )
        session.add(c)
        session.flush()
    existing = session.scalar(
        select(Outreach).where(
            Outreach.candidate_ref == policy.candidate_ref,
            (Outreach.contact_id == c.id) | (Outreach.company_key == contact.company_key),
        )
    )
    if existing:
        if existing.contact_id != c.id or existing.owner != policy.owner:
            raise CommunicationError("communication_already_owned_or_company_contacted")
        return view(existing)
    row = Outreach(
        id=str(uuid4()),
        campaign_id=policy.id,
        candidate_ref=policy.candidate_ref,
        contact_id=c.id,
        company_key=contact.company_key,
        owner=policy.owner,
        status="contact_discovered",
        version=1,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.flush()
    return record(
        session,
        row,
        "discover:" + row.id,
        digest(contact.model_dump(mode="json")),
        "discover",
        policy.owner,
        now,
        None,
    )


def authorized(policy, row, contact, now, sending=False):
    if not policy.starts_at <= now < policy.expires_at:
        raise CommunicationError("campaign_expired_or_not_started")
    if row.owner != "careerpilot" or policy.owner != "careerpilot":
        raise CommunicationError("communication_owned_elsewhere")
    if contact.opted_out or not contact.verified:
        raise CommunicationError("contact_excluded_or_unverified")
    if sending and not policy.allow_mock_send:
        raise CommunicationError("campaign_draft_only")


def command(session, outreach_id, event_id, action, actor, version, now, payload=None):
    payload = payload or {}
    fingerprint = digest(
        {
            "id": outreach_id,
            "action": action,
            "actor": actor,
            "version": version,
            "payload": payload,
        }
    )
    lock(session, "communication-event:" + event_id)
    prior = session.get(CommunicationEvent, event_id)
    if prior:
        if prior.fingerprint != fingerprint:
            raise CommunicationError("idempotency_key_reused")
        return prior.details["result"]
    row = session.scalar(select(Outreach).where(Outreach.id == outreach_id).with_for_update())
    if not row or row.version != version:
        raise CommunicationError("outreach_version_conflict")
    contact = session.get(RecruiterContact, row.contact_id)
    policy = CampaignPolicy.model_validate(session.get(OutreachCampaign, row.campaign_id).policy)
    old = row.status
    if action == "verify":
        if actor != "manual":
            raise CommunicationError("manual_verification_required")
        source_hash = verify_contact(
            ContactInput.model_validate(contact.details),
            payload.get("excluded_domains", ()),
            payload.get("excluded_emails", ()),
        )
        if contact.opted_out:
            raise CommunicationError("contact_opted_out")
        contact.verified = True
        contact.details = {**contact.details, "source_text": contact.details["source_text"]}
        move(row, "contact_verified")
        row.blocker = None
        payload = {**payload, "verified_source_hash": source_hash}
    elif action == "prepare":
        authorized(policy, row, contact, now)
        if actor != row.owner:
            raise CommunicationError("owner_mismatch")
        content = MessageContent.model_validate(payload["content"])
        company_sources = content.evidence.get("company", {})
        if (
            content.evidence.get("candidate_ref") != row.candidate_ref
            or not company_sources
            or any(
                urlsplit(fact.get("source_url", "")).hostname
                not in {contact.email.rsplit("@", 1)[1], "www." + contact.email.rsplit("@", 1)[1]}
                for fact in company_sources.values()
            )
        ):
            raise CommunicationError("message_candidate_or_company_mismatch")
        if content.fingerprint() != content.content_hash or not content.attachment.approved:
            raise CommunicationError("content_hash_mismatch")
        if row.status not in {"contact_verified"}:
            raise CommunicationError("draft_requires_verified_state")
        move(row, "draft_prepared")
        row.content = content.model_dump(mode="json")
        row.approved_hash = None
        raw = mime_message(policy.account, contact.email, content, row.id)
        session.add(
            CommunicationOutbox(
                id=event_id,
                outreach_id=row.id,
                kind="draft",
                status="pending",
                account=policy.account,
                recipient=contact.email,
                local_day=now.astimezone(ZoneInfo(policy.timezone)).date().isoformat(),
                payload={
                    "raw": raw,
                    "raw_hash": raw_hash(raw),
                    "content_hash": content.content_hash,
                },
                created_at=now,
            )
        )
    elif action == "approve":
        authorized(policy, row, contact, now)
        if (
            actor != "manual"
            or not row.draft_id
            or payload.get("content_hash") != row.content["content_hash"]
        ):
            raise CommunicationError("manual_exact_draft_approval_required")
        move(row, "approved")
        row.approved_hash = payload["content_hash"]
    elif action == "send":
        authorized(policy, row, contact, now, sending=True)
        other_owner = session.scalar(
            select(Outreach.id)
            .where(Outreach.contact_id == row.contact_id, Outreach.owner.in_(["bear", "manual"]))
            .limit(1)
        )
        if other_owner:
            raise CommunicationError("recipient_reserved_by_other_owner")
        if (
            actor != "careerpilot"
            or not row.approved_hash
            or row.approved_hash != row.content["content_hash"]
        ):
            raise CommunicationError("approved_owner_required")
        # One lock across all campaigns/owners for this designated account.
        lock(session, "send-account:" + policy.account)
        local_day = now.astimezone(ZoneInfo(policy.timezone)).date().isoformat()
        previous = session.scalar(
            select(func.count())
            .select_from(CommunicationOutbox)
            .where(CommunicationOutbox.outreach_id == row.id, CommunicationOutbox.kind == "send")
        )
        if previous:
            raise CommunicationError("prior_send_attempt_requires_manual_resolution")
        reservations = session.scalars(
            select(CommunicationOutbox).where(
                CommunicationOutbox.account == policy.account, CommunicationOutbox.kind == "send"
            )
        ).all()
        if any(r.recipient == contact.email for r in reservations):
            raise CommunicationError("recipient_already_contacted_or_reserved")
        used = sum(
            r.created_at.astimezone(ZoneInfo(policy.timezone)).date().isoformat() == local_day
            for r in reservations
        )
        if used >= policy.daily_limit:
            raise CommunicationError("daily_sending_limit")
        draft = session.scalar(
            select(CommunicationOutbox).where(
                CommunicationOutbox.outreach_id == row.id,
                CommunicationOutbox.kind == "draft",
                CommunicationOutbox.status == "done",
            )
        )
        if not draft:
            raise CommunicationError("provider_draft_required")
        move(row, "sending")
        session.add(
            CommunicationOutbox(
                id=event_id,
                outreach_id=row.id,
                kind="send",
                status="pending",
                account=policy.account,
                recipient=contact.email,
                local_day=local_day,
                payload={**draft.payload, "draft_id": row.draft_id},
                created_at=now,
            )
        )
    elif action == "opt_out":
        if actor != "manual":
            raise CommunicationError("manual_action_required")
        contact.opted_out = True
        move(row, "opted_out")
        row.blocker = "recipient_opted_out"
    elif action == "close":
        if actor != "manual":
            raise CommunicationError("manual_action_required")
        move(row, "closed")
    else:
        raise CommunicationError("unknown_communication_action")
    return record(session, row, event_id, fingerprint, action, actor, now, old)


def dispatch(sessions, gmail, outbox_id, now):
    if type(gmail) is not GmailAdapter or type(gmail.transport) is not MockGmailTransport:
        raise CommunicationError("sandbox_gmail_required")
    with sessions.begin() as s:
        item = s.scalar(
            select(CommunicationOutbox).where(CommunicationOutbox.id == outbox_id).with_for_update()
        )
        if not item or item.status != "pending":
            return {"dispatched": False}
        row = s.get(Outreach, item.outreach_id, with_for_update=True)
        policy = CampaignPolicy.model_validate(s.get(OutreachCampaign, row.campaign_id).policy)
        try:
            authorized(
                policy,
                row,
                s.get(RecruiterContact, row.contact_id),
                now,
                sending=item.kind == "send",
            )
            if (
                gmail.account != policy.account
                or raw_hash(item.payload["raw"]) != item.payload["raw_hash"]
            ):
                raise CommunicationError("dispatch_account_or_hash_mismatch")
            if (
                MessageContent.model_validate(row.content).fingerprint()
                != item.payload["content_hash"]
            ):
                raise CommunicationError("persisted_content_changed")
            if (
                item.kind == "send"
                and item.local_day != now.astimezone(ZoneInfo(policy.timezone)).date().isoformat()
            ):
                raise CommunicationError("send_reservation_day_expired")
            if item.kind == "send" and (
                row.status != "sending" or row.approved_hash != item.payload["content_hash"]
            ):
                raise CommunicationError("send_authorization_changed")
        except CommunicationError as exc:
            item.status = "failed"
            item.error = str(exc)
            row.blocker = str(exc)
            if row.status in {"sending", "draft_prepared"}:
                old = row.status
                move(row, "delivery_failed")
                record(
                    s,
                    row,
                    "dispatch-block:" + item.id,
                    digest(item.id),
                    "dispatch_blocked",
                    "careerpilot",
                    now,
                    old,
                )
            return {"dispatched": False, "error": str(exc)}
        item.status = "dispatching"
        item.dispatched_at = now
        kind = item.kind
        data = dict(item.payload)
    # Never perform the provider action inside a DB transaction that might roll back.
    try:
        receipt = (
            gmail.create_draft(data["raw"])
            if kind == "draft"
            else gmail.send_draft(data["draft_id"], data["raw"])
        )
        if (
            not isinstance(receipt, dict)
            or not str(receipt.get("id", "")).startswith("sandbox-")
            or (kind == "send" and not str(receipt.get("threadId", "")).startswith("sandbox-"))
        ):
            raise CommunicationError("provider_receipt_invalid")
        outcome = "done"
        error = None
    except DeliveryRejected as exc:
        receipt = None
        outcome = "failed"
        error = str(exc)
    except Exception:
        # Includes OAuth, transport, malformed response and unexpected SDK errors.
        # Conservatively unknown until examined; no retry loop.
        receipt = None
        outcome = "uncertain"
        error = "provider_outcome_requires_verification"
    with sessions.begin() as s:
        item = s.get(CommunicationOutbox, outbox_id, with_for_update=True)
        row = s.get(Outreach, item.outreach_id, with_for_update=True)
        if item.status != "dispatching":
            return {"dispatched": True, "status": item.status}
        item.status = outcome
        item.receipt = receipt
        item.error = error
        old = row.status
        row.blocker = error
        if outcome == "done":
            if kind == "draft":
                row.draft_id = receipt["id"]
                row.version += 1
            else:
                row.message_id = receipt["id"]
                row.thread_id = receipt["threadId"]
                if row.status != "opted_out":
                    move(row, "sent")
        elif row.status != "opted_out":
            move(row, "needs_verification" if outcome == "uncertain" else "delivery_failed")
        record(
            s,
            row,
            "dispatch-result:" + item.id,
            digest({"outcome": outcome, "receipt": receipt}),
            "provider_result",
            "careerpilot",
            now,
            old,
        )
    return {"dispatched": True, "status": outcome}


def recover_stale(sessions, now):
    count = 0
    with sessions.begin() as s:
        items = s.scalars(
            select(CommunicationOutbox)
            .where(
                CommunicationOutbox.status == "dispatching",
                CommunicationOutbox.dispatched_at < now - timedelta(minutes=5),
            )
            .with_for_update()
        ).all()
        for item in items:
            row = s.get(Outreach, item.outreach_id, with_for_update=True)
            old = row.status
            item.status = "uncertain"
            item.error = row.blocker = "worker_interrupted_verify_delivery"
            if row.status != "opted_out":
                move(row, "needs_verification")
            record(s, row, "recover:" + item.id, digest(item.id), "recover", "manual", now, old)
            count += 1
    return count


def reconcile(sessions, gmail, outbox_id, now, actor="manual"):
    if type(gmail) is not GmailAdapter or type(gmail.transport) is not MockGmailTransport:
        raise CommunicationError("sandbox_gmail_required")
    if actor != "manual":
        raise CommunicationError("manual_reconciliation_required")
    with sessions() as s:
        item = s.get(CommunicationOutbox, outbox_id)
        if (
            not item
            or item.kind != "send"
            or item.status != "uncertain"
            or gmail.account != item.account
        ):
            raise CommunicationError("uncertain_send_required")
        raw = item.payload["raw"]
    receipt = gmail.reconcile(raw)
    with sessions.begin() as s:
        item = s.get(CommunicationOutbox, outbox_id, with_for_update=True)
        if item.status != "uncertain":
            raise CommunicationError("reconciliation_conflict")
        row = s.get(Outreach, item.outreach_id, with_for_update=True)
        old = row.status
        item.status = "done"
        item.receipt = receipt
        item.error = None
        row.message_id = receipt["id"]
        row.thread_id = receipt["threadId"]
        row.blocker = None
        if row.status != "opted_out":
            move(row, "sent")
        return record(s, row, "reconcile:" + item.id, digest(receipt), "reconcile", actor, now, old)
