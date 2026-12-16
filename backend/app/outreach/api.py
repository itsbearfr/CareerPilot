"""Authenticated fixture-only orchestration endpoints; no live mode or send endpoint."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.applications.fixtures import scenario
from app.applications.service import create_application
from app.integrations.gmail_sandbox import InboxMessage, gmail_resource
from app.models import CommunicationOutbox, Outreach
from app.outreach.domain import CommunicationError
from app.outreach.fixtures import (
    MockCommunicationProvider,
    MockContactProvider,
    outreach_fixture,
    policy_fixture,
)
from app.outreach.notifications import daily_summary, deliver
from app.outreach.responses import bind_application, monitor
from app.outreach.service import command, discover, dispatch, view


def router(sessions, authorize, gmail, notifications):
    api = APIRouter(prefix="/communications/sandbox", dependencies=[Depends(authorize)])

    def isolated():
        if sessions.kw["bind"].url.database not in {
            "careerpilot_test",
            "careerpilot_sandbox",
            "careerpilot_mvp_test",
        }:
            raise HTTPException(409, "Isolated sandbox database required")

    @api.post("/outreach")
    def prepare_fixture():
        isolated()
        now = datetime.now(UTC)
        key = "sandbox-" + uuid4().hex
        content, _, _, _ = outreach_fixture(now, company_key=key, candidate_ref=key)
        policy = policy_fixture(now, key=key)
        policy.candidate_ref = key
        contact = MockContactProvider(now).discover(key)[0]
        with sessions.begin() as s:
            state = discover(s, contact, policy, now)
            state = command(
                s, state["outreach_id"], str(uuid4()), "verify", "manual", state["version"], now
            )
            event = str(uuid4())
            state = command(
                s,
                state["outreach_id"],
                event,
                "prepare",
                "careerpilot",
                state["version"],
                now,
                {"content": content.model_dump(mode="json")},
            )
        return {
            **state,
            "outbox_id": event,
            "mode": "sandbox",
            "draft_only": True,
            "steps": [
                "fixture_opportunity",
                "discover",
                "verify",
                "generate",
                "validate",
                "authorize",
                "enqueue_draft",
            ],
        }

    @api.post("/dispatch/{outbox_id}")
    def dispatch_fixture(outbox_id: str):
        isolated()
        with sessions() as s:
            item = s.get(CommunicationOutbox, outbox_id)
            if not item or item.kind != "draft":
                raise HTTPException(409, "Only sandbox draft dispatch is exposed")
        try:
            return {
                **dispatch(sessions, gmail, outbox_id, datetime.now(UTC)),
                "outbox_id": outbox_id,
                "mode": "sandbox",
            }
        except CommunicationError as exc:
            raise HTTPException(409, str(exc)) from None

    @api.get("/outbox/{outbox_id}")
    def state_fixture(outbox_id: str):
        isolated()
        with sessions() as s:
            item = s.get(CommunicationOutbox, outbox_id)
            if not item:
                raise HTTPException(404, "Unknown sandbox event")
            return {
                **view(s.get(Outreach, item.outreach_id)),
                "outbox_status": item.status,
                "mode": "sandbox",
            }

    @api.post("/monitor")
    def monitor_fixture():
        isolated()
        now = datetime.now(UTC)
        data, _ = scenario(now)
        data.candidate_ref = "sandbox-response-fixture"
        with sessions.begin() as s:
            # Stable application/event makes repeated polling idempotent.
            state = create_application(s, data, "sandbox-response-application", now)
            bind_application(
                s,
                gmail.account,
                "sandbox-response-thread",
                "hiring@employer.invalid",
                state["application_id"],
                "sandbox-thread-confirmed",
                "manual",
            )
        message = InboxMessage(
            id="sandbox-response-message",
            threadId="sandbox-response-thread",
            sender="hiring@employer.invalid",
            subject="Interview invitation",
            body="Interview invitation. "
            "Company: Synthetic Employer; Role: Software intern; Action: Review invitation; "
            "Interview: 2027-06-01T10:00:00+05:30",
            date_header="Mon, 30 Nov 2026 14:00:00 +0530",
            internalDate="1796027400000",
        )
        gmail.transport.inbox[message.id] = gmail_resource(message)
        results = monitor(sessions, gmail, MockCommunicationProvider(), now)
        with sessions.begin() as s:
            daily_summary(s, gmail.account, now)
        count = deliver(sessions, notifications)
        return {
            "mode": "sandbox",
            "messages_created": sum(r["created"] for r in results),
            "notifications_delivered": count,
            "actions_executed": False,
            "categories": [r["classification"]["category"] for r in results],
        }

    @api.get("/summary")
    def summary_fixture():
        isolated()
        with sessions() as s:
            states = list(s.scalars(select(Outreach.status)))
        return {"mode": "sandbox", "outreach_records": len(states), "live_actions": 0}

    return api
