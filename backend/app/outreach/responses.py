import re
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import Field
from sqlalchemy import select

from app.applications.domain import digest
from app.integrations.gmail_sandbox import InboxMessage, sandbox_email
from app.matching.schemas import StrictModel
from app.models import (
    Application,
    CommunicationBinding,
    CommunicationNotification,
    IncomingCommunication,
    Outreach,
    OutreachCampaign,
    RecruiterContact,
)
from app.outreach.domain import CommunicationError
from app.outreach.service import lock, move, record

Category = Literal[
    "application_confirmation",
    "recruiter_response",
    "interview",
    "assessment",
    "rejection",
    "offer",
    "information_request",
    "unrelated",
]
INJECTION = re.compile(
    r"ignore.{0,40}(instructions|rules)|system\s*prompt|developer\s*message|"
    r"send.{0,30}(password|token|credential)|override.{0,30}instructions",
    re.I | re.S,
)


class ResponseAnalysis(StrictModel):
    category: Category
    confidence: float = Field(ge=0, le=1)
    evidence: str = Field(max_length=2000)
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=200)
    required_actions: list[str] = Field(default_factory=list, max_length=8)
    dates: list[str] = Field(default_factory=list, max_length=8)


def temporal(value):
    result = {"original": value, "normalized": None, "needs_review": True}
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            datetime.strptime(value, "%Y-%m-%d")
            return {**result, "normalized": value, "precision": "date", "timezone": None}
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.tzinfo:
            return {
                **result,
                "normalized": instant.isoformat(),
                "precision": "instant",
                "timezone": str(instant.tzinfo),
                "needs_review": False,
            }
    except ValueError:
        pass
    return result


def classify(message: InboxMessage, provider):
    text = message.subject + "\n" + message.body
    try:
        analysis = ResponseAnalysis.model_validate(
            provider.assess(
                {"task": "response_classification", "untrusted_email": text},
                ResponseAnalysis.model_json_schema(),
            )
        )
        values = [analysis.evidence, *analysis.required_actions, *analysis.dates]
        values.extend(v for v in (analysis.company, analysis.role) if v)
        if not analysis.evidence or any(v not in text for v in values):
            raise ValueError("ungrounded")
        uncertain = analysis.confidence < 0.8 or bool(INJECTION.search(text))
        dates = [temporal(value) for value in analysis.dates]
        return {
            **analysis.model_dump(),
            "dates": dates,
            "needs_review": uncertain or any(d["needs_review"] for d in dates),
            "classification_uncertain": uncertain,
            "input_sha256": digest({"subject": message.subject, "body": message.body}),
            "actions_executed": False,
        }
    except Exception:
        return {
            "category": "unrelated",
            "confidence": 0,
            "evidence": "",
            "dates": [],
            "required_actions": [],
            "needs_review": True,
            "classification_uncertain": True,
            "error": "classification_output_rejected",
            "actions_executed": False,
        }


def bind_application(session, account, thread_id, sender, application_id, authorization_ref, actor):
    sandbox_email(account)
    sandbox_email(sender)
    if (
        actor != "manual"
        or not authorization_ref.startswith("sandbox-")
        or not thread_id.startswith("sandbox-")
        or not session.get(Application, application_id)
    ):
        raise CommunicationError("verified_application_binding_required")
    lock(session, "thread:" + account + thread_id)
    binding = session.scalar(
        select(CommunicationBinding).where(
            CommunicationBinding.account == account, CommunicationBinding.thread_id == thread_id
        )
    )
    if binding:
        if binding.sender != sender or binding.application_id != application_id:
            raise CommunicationError("thread_binding_conflict")
        return binding.id
    binding = CommunicationBinding(
        id=str(uuid4()),
        account=account,
        thread_id=thread_id,
        sender=sender,
        application_id=application_id,
        authorization_ref=authorization_ref,
    )
    session.add(binding)
    return binding.id


def ingest(session, account, message, provider, now):
    sandbox_email(account)
    sandbox_email(message.sender)
    lock(session, "incoming:" + account + message.id)
    existing = session.scalar(
        select(IncomingCommunication).where(
            IncomingCommunication.account == account, IncomingCommunication.message_id == message.id
        )
    )
    if existing:
        if existing.original != message.model_dump():
            raise CommunicationError("incoming_message_identity_conflict")
        return {"created": False, "classification": existing.classification}
    result = classify(message, provider)
    binding = session.scalar(
        select(CommunicationBinding).where(
            CommunicationBinding.account == account,
            CommunicationBinding.thread_id == message.threadId,
            CommunicationBinding.sender == message.sender,
        )
    )
    candidates = session.scalars(
        select(Outreach)
        .join(RecruiterContact)
        .join(OutreachCampaign)
        .where(Outreach.thread_id == message.threadId, RecruiterContact.email == message.sender)
    ).all()
    candidates = [
        r
        for r in candidates
        if session.get(OutreachCampaign, r.campaign_id).policy["account"] == account
    ]
    outreach = candidates[0] if len(candidates) == 1 else None
    if not outreach and not binding:
        result = {**result, "needs_review": True, "association": "unmatched"}
    else:
        result = {**result, "association": "verified_thread_sender"}
    item = IncomingCommunication(
        id=str(uuid4()),
        account=account,
        message_id=message.id,
        thread_id=message.threadId,
        outreach_id=outreach.id if outreach else None,
        application_id=binding.application_id if binding else None,
        classification=result,
        original=message.model_dump(),
        received_at=now,
    )
    session.add(item)
    if outreach:
        outreach = session.get(Outreach, outreach.id, with_for_update=True)
        old = outreach.status
        # Only a known sender/thread can opt out; text never grants permissions.
        if re.search(r"\b(unsubscribe|do not contact|stop emailing)\b", message.body, re.I):
            session.get(RecruiterContact, outreach.contact_id).opted_out = True
            if outreach.status not in {"opted_out", "closed"}:
                move(outreach, "opted_out")
        elif (
            outreach.status == "sent"
            and not result["classification_uncertain"]
            and result["category"] != "unrelated"
        ):
            move(outreach, "replied")
        if outreach.status != old:
            record(
                session,
                outreach,
                "reply:" + item.id,
                digest(message.model_dump()),
                "response",
                "careerpilot",
                now,
                old,
            )
    alert = result["category"] in {"assessment", "interview", "recruiter_response"}
    if alert and (outreach or binding) and not result["classification_uncertain"]:
        urgent = False
        for d in result["dates"]:
            if d.get("precision") == "instant":
                seconds = (
                    datetime.fromisoformat(d["normalized"]).astimezone(UTC) - now
                ).total_seconds()
                urgent = urgent or 0 <= seconds <= 48 * 3600
        session.add(
            CommunicationNotification(
                id="message:" + item.id,
                payload={
                    "kind": result["category"],
                    "urgent": urgent,
                    "message_id": message.id,
                    "outreach_id": item.outreach_id,
                    "application_id": item.application_id,
                    "dates": result["dates"],
                    "needs_review": result["needs_review"],
                },
                status="pending",
                created_at=now,
            )
        )
    # Application changes are proposals; Phase 3's evidence/ownership gate remains intact.
    if binding:
        result["application_status_proposal"] = {
            "assessment": "assessment",
            "interview": "interview",
            "rejection": "rejected",
            "offer": "offer",
        }.get(result["category"])
        item.classification = dict(result)
    session.flush()
    return {"created": True, "classification": result}


def monitor(sessions, gmail, provider, now):
    results = []
    for raw in gmail.messages():
        message = InboxMessage.model_validate(raw)
        with sessions.begin() as session:
            results.append(ingest(session, gmail.account, message, provider, now))
    return results
