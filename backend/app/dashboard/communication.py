"""User-supplied message review in existing inbox/notification tables; no Gmail reads."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import or_, select, text

from app.applications.domain import digest
from app.models import Application, CommunicationNotification, IncomingCommunication
from app.outreach.historical_review import HistoricalMessage, analyze


def review(session, payload):
    subject, body = payload.get("subject", ""), payload.get("body", "")
    if not isinstance(body, str) or not 0 < len(body) <= 30000 or len(subject) > 500:
        raise ValueError("bounded_message_required")
    reference = payload.get("reference", "")
    if not reference or len(reference) > 200:
        raise ValueError("original_message_reference_required")
    app_id = payload.get("application_id") or None
    application = session.get(Application, app_id) if app_id else None
    if app_id and (not application or application.mode != "assisted"):
        raise ValueError("assisted_application_required")
    account = "local-user-message-review"
    identity = digest({"reference": reference, "account": account})
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "user-message:" + identity},
    )
    original = {"subject": subject, "body": body, "reference": reference}
    existing = session.scalar(
        select(IncomingCommunication).where(
            IncomingCommunication.account == account, IncomingCommunication.message_id == identity
        )
    )
    if existing:
        if existing.original != original or existing.application_id != app_id:
            raise ValueError("message_identity_conflict")
        return {"created": False, "result": existing.classification}
    now = datetime.now(UTC)
    message = HistoricalMessage(
        id=identity,
        thread_id=identity,
        sender="user-supplied",
        subject=subject,
        body=body,
        date_header="",
        sent_at=None,
        received_at=now.isoformat(),
        label_ids=[],
        source_sha256=digest(original),
    )
    result = analyze(message)
    result.update(
        source="user_pasted_not_provider_verified",
        association="user_confirmed" if app_id else "unmatched",
        notification="local_review_only",
        historical_test_only=False,
    )
    # No category changes application state automatically. Consent/opt-out language is a hold.
    import re

    result["contact_hold"] = bool(
        re.search(r"unsubscribe|do not contact|stop (?:emailing|contacting)", body, re.I)
    )
    result["follow_up"] = (
        "Do not contact; review opt-out"
        if result["contact_hold"]
        else ("Review the employer's instructions; no automatic reply or follow-up")
    )
    session.add(
        IncomingCommunication(
            id=str(uuid4()),
            account=account,
            message_id=identity,
            thread_id=identity,
            application_id=app_id,
            classification=result,
            original=original,
            received_at=now,
        )
    )
    session.add(
        CommunicationNotification(
            id="product-response:" + identity,
            payload={
                "destination": "local_review",
                "category": result["analysis"]["category"],
                "application_id": app_id,
                "source": "user_pasted",
                "live": False,
            },
            status="review",
            created_at=now,
        )
    )
    session.flush()
    return {"created": True, "result": result}


def records(session):
    return [
        {
            "id": r.message_id,
            "application_id": r.application_id,
            "subject": r.original["subject"],
            "result": {
                **r.classification,
                "follow_up": r.classification.get(
                    "follow_up", "Review privately; no automatic reply or action"
                ),
            },
            "received_at": r.received_at.isoformat(),
        }
        for r in session.scalars(
            select(IncomingCommunication)
            .where(
                or_(
                    IncomingCommunication.account == "local-user-message-review",
                    (
                        IncomingCommunication.classification["source"].as_string()
                        == "campaign_gmail_readonly"
                    )
                    & (IncomingCommunication.classification["category"].as_string() != "outbound"),
                )
            )
            .order_by(IncomingCommunication.received_at.desc())
        ).all()
    ]
