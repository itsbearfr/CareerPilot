from typing import Protocol
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select

from app.models import CommunicationNotification, IncomingCommunication
from app.outreach.domain import CommunicationError, sandbox_email
from app.outreach.service import lock


class NotificationProvider(Protocol):
    def send(self, key: str, payload: dict) -> dict: ...


class MockNotifications:
    def __init__(self):
        self.delivered = {}

    def send(self, key, payload):
        self.delivered.setdefault(key, payload)
        return {
            "id": "sandbox-notification-" + str(list(self.delivered).index(key)),
            "mode": "sandbox",
        }


class SandboxTelegramAdapter:
    """Prepared Telegram shape; token/chat and transport cannot be live."""

    def __init__(self, transport):
        if type(transport) is not httpx.MockTransport:
            raise CommunicationError("mock_notification_transport_required")
        self.client = httpx.Client(
            transport=transport, timeout=10, trust_env=False, follow_redirects=False
        )

    def send(self, key, payload):
        response = self.client.post(
            "https://api.telegram.org/botsandbox-token/sendMessage",
            json={
                "chat_id": "sandbox-chat",
                "text": str(payload),
                "disable_notification": not payload.get("urgent", False),
            },
        )
        if not response.is_success or not response.json().get("ok"):
            raise CommunicationError("notification_outcome_unknown")
        return {"id": str(response.json()["result"]["message_id"]), "mode": "sandbox"}

    def close(self):
        self.client.close()


def daily_summary(session, account, now, timezone="Asia/Kolkata"):
    sandbox_email(account)
    day = now.astimezone(ZoneInfo(timezone)).date()
    key = "summary:" + account + ":" + str(day)
    lock(session, key)
    existing = session.get(CommunicationNotification, key)
    if existing:
        return existing.payload
    rows = session.scalars(
        select(IncomingCommunication).where(IncomingCommunication.account == account)
    ).all()
    counts = {}
    for row in rows:
        if row.received_at.astimezone(ZoneInfo(timezone)).date() == day:
            category = row.classification["category"]
            counts[category] = counts.get(category, 0) + 1
    payload = {"kind": "daily_summary", "day": str(day), "timezone": timezone, "counts": counts}
    session.add(
        CommunicationNotification(id=key, payload=payload, status="pending", created_at=now)
    )
    return payload


def deliver(sessions, provider):
    # Notification rows are a transactional outbox created with the classified message.
    # dispatching/uncertain is never auto-retried (Telegram has no idempotency guarantee).
    if type(provider) not in {MockNotifications, SandboxTelegramAdapter}:
        raise CommunicationError("sandbox_notification_provider_required")
    with sessions() as session:
        keys = list(
            session.scalars(
                select(CommunicationNotification.id).where(
                    CommunicationNotification.status == "pending"
                )
            )
        )
    delivered = 0
    for key in keys:
        with sessions.begin() as session:
            row = session.get(CommunicationNotification, key, with_for_update=True)
            if row.status != "pending":
                continue
            row.status = "dispatching"
            payload = dict(row.payload)
        try:
            receipt = provider.send(key, payload)
        except Exception:
            with sessions.begin() as session:
                row = session.get(CommunicationNotification, key, with_for_update=True)
                row.status = "uncertain"
            continue
        with sessions.begin() as session:
            row = session.get(CommunicationNotification, key, with_for_update=True)
            row.status = "done"
            row.receipt = receipt
        delivered += 1
    return delivered
