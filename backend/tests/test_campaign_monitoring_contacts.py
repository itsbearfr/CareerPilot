import base64
import csv
import io
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from app.applications.domain import ApplicationError
from app.campaigns import monitoring, prospects
from test_application_postgres import db  # noqa: F401


def csv_bytes(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=prospects.HEADERS)
    writer.writeheader()
    for row in rows:
        writer.writerow({**dict.fromkeys(prospects.HEADERS, ""), **row})
    return out.getvalue().encode()


def mail(
    mid="incoming", text="Please stop contacting us", sender="jobs@company.invalid", labels=()
):
    return {
        "id": mid,
        "threadId": "thread1",
        "labelIds": list(labels),
        "internalDate": "1796644800000",
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "Subject", "value": "Internship enquiry"},
            ],
            "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()},
        },
    }


def test_csv_validates_preserves_and_never_verifies():
    raw = csv_bytes(
        [
            {"company": "  Example  AI ", "email": "HR@Example.invalid", "type": "hiring inbox"},
            {"company": "Example AI", "email": "hr@example.invalid"},
            {"company": "Other", "email": "support@other.invalid"},
            {"company": "bad", "email": "not an email"},
        ]
    )
    rows, summary = prospects.parse_contacts(raw, "2026-12-06")
    assert summary["rows"] == 4 and summary["unique_emails"] == 2
    assert summary["invalid_row_numbers"] == [5]
    assert rows[0]["original"]["email"] == "HR@Example.invalid"
    assert rows[0]["verification"] == "unverified" and rows[0]["startup"] is None
    assert rows[2]["suppression_reason"] == "unrelated_service_inbox"


def test_csv_wrong_schema_rejected():
    with pytest.raises(ApplicationError, match="schema"):
        prospects.parse_contacts(b"email,company\na,b", "2026-12-06")


@pytest.mark.parametrize(
    "local", ["support", "info", "legal", "security", "privacy", "billing", "accommodation"]
)
def test_service_inboxes_never_selected(local):
    c = SimpleNamespace(
        verified=True,
        opted_out=False,
        company_key="x",
        id="x",
        email=local + "@company.invalid",
        details={
            "professional_verification": {
                "current": True,
                "source_url": "https://company.invalid/jobs",
                "evidence_sha256": "a" * 64,
                "purpose": "current_job_invitation",
            }
        },
    )
    assert prospects.select_contact([c]) == []


def test_csv_type_does_not_authorize_contact():
    c = SimpleNamespace(
        verified=False,
        opted_out=False,
        company_key="x",
        id="x",
        email="hr@company.invalid",
        details={},
    )
    assert prospects.select_contact([c]) == []


def test_speculative_inquiry_requires_verified_facts_and_current_company_evidence():
    now = datetime.now(UTC)
    c = SimpleNamespace(
        id="synthetic",
        company_key="synthetic",
        email="careers@synthetic.invalid",
        verified=True,
        opted_out=False,
        details={
            "professional_verification": {
                "current": True,
                "source_url": "https://synthetic.invalid/careers",
                "evidence_sha256": "a" * 64,
                "purpose": "hiring_inbox",
                "observed_at": now.isoformat(),
            },
            "prospect": {
                "company": "Synthetic",
                "relevance_evidence_sha256": "b" * 64,
                "relevance_sentence": "Your documented AI product is relevant to my interests.",
                "relevant_candidate_skills": ["Python", "invented skill"],
            },
        },
    )
    cfg = {
        "campaign_id": "synthetic",
        "outreach_package": {"account": "candidate@careerpilot.invalid"},
        "approved_facts": {
            "name": "Synthetic",
            "degree": "Verified degree",
            "availability_summer": "Approved summer availability",
            "availability_remote": "Approved remote availability",
        },
        "profile": {"candidate": {"skills": {"status": "verified", "value": ["Python"]}}},
    }
    result = prospects.enquiries([c], cfg, now)
    assert len(result) == 1 and result[0]["speculative"]
    assert "exploratory" in result[0]["package"]["body"]
    assert "invented skill" not in result[0]["package"]["body"]
    assert prospects.enquiries([c], cfg, now + timedelta(days=2)) == []
    c.opted_out = True
    assert prospects.enquiries([c], cfg, now) == []


@pytest.mark.parametrize(
    "text,category",
    [
        ("Please stop contacting us", "opt_out"),
        ("Delivery failed permanently", "delivery_failed"),
        ("Delivery incomplete. We will keep trying", "delivery_delayed"),
        ("Interview invitation for 2027-05-20", "interview"),
        ("Thanks for your interest", "related_message_requires_review"),
    ],
)
def test_monitor_stops_followups_for_every_inbound(text, category):
    _, result = monitoring.classify_message(mail(text=text), "candidate@careerpilot.invalid")
    assert result["category"] == category and result["followup_stop"] is True
    assert result["actions_executed"] is False


def test_own_original_is_not_a_reply():
    _, result = monitoring.classify_message(
        mail(sender="candidate@careerpilot.invalid", labels=["SENT"]),
        "candidate@careerpilot.invalid",
    )
    assert result["category"] == "outbound" and not result["followup_stop"]


def test_monitor_only_get_known_thread_and_exact_reference():
    calls = []
    original = mail("original", sender="candidate@careerpilot.invalid", labels=["SENT"])

    def transport(r):
        calls.append(r)
        assert r.method == "GET"
        if r.url.path.endswith("/threads/thread1"):
            return httpx.Response(200, json={"id": "thread1", "messages": [original]})
        assert r.url.path.endswith("/messages")
        assert "careerpilot-" in r.url.params["q"] and "company.invalid" not in r.url.params["q"]
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        rows = monitoring.inspect_thread(
            client,
            "synthetic",
            {"receipt": {"id": "original", "threadId": "thread1"}, "operation_id": "original-op"},
            remaining=[4],
        )
    assert len(rows) == 1 and len(calls) == 2


@pytest.mark.parametrize(
    "data",
    [
        {"id": "wrong", "messages": []},
        {"id": "thread1", "messages": []},
        {"id": "thread1", "messages": [mail("other")]},
    ],
)
def test_incomplete_or_wrong_thread_cannot_clear_followup(data):
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=data))
    ) as client:
        with pytest.raises(ApplicationError):
            monitoring.inspect_thread(
                client,
                "synthetic",
                {
                    "receipt": {"id": "original", "threadId": "thread1"},
                    "operation_id": "original-op",
                },
                remaining=[4],
            )


def test_no_budget_no_request():
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: pytest.fail("unexpected request"))
    ) as client:
        with pytest.raises(ApplicationError, match="budget"):
            monitoring.get_json(client, "synthetic", "/messages", {}, remaining=[0])


def test_send_endpoint_rejected():
    with pytest.raises(ApplicationError, match="endpoint"):
        monitoring.get_json(None, "synthetic", "/messages/send/anything", {}, remaining=[2])


@pytest.mark.integration
def test_import_and_monitor_replay_preserves_optout(db):  # noqa: F811
    from app.models import RecruiterContact
    from sqlalchemy import select

    now = datetime.now(UTC)
    rows, _ = prospects.parse_contacts(
        csv_bytes([{"company": "Synthetic Example", "email": "hiring@synthetic.invalid"}] * 2),
        "2026-12-06",
    )
    with db() as s:
        try:
            first = prospects.import_contacts(
                s,
                rows,
                permission={"personal_job_search": True, "evidence_sha256": "a" * 64},
                now=now,
            )
            assert first == {"inserted_contacts": 1, "added_source_rows": 2, "replayed_rows": 0}
            c = s.scalar(select(RecruiterContact).where(RecruiterContact.email == rows[0]["email"]))
            c.opted_out = True
            second = prospects.import_contacts(
                s,
                rows,
                permission={"personal_job_search": True, "evidence_sha256": "a" * 64},
                now=now + timedelta(days=1),
            )
            assert second["replayed_rows"] == 2 and c.opted_out
            m, result = monitoring.classify_message(mail(), "synthetic@careerpilot.invalid")
            assert monitoring.store_message(
                s, "synthetic@careerpilot.invalid", "synthetic-op", m, result, now
            )
            assert not monitoring.store_message(
                s, "synthetic@careerpilot.invalid", "synthetic-op", m, result, now
            )
        finally:
            s.rollback()


@pytest.mark.integration
def test_monitor_pipeline_cancels_and_deduplicates(monkeypatch):
    # Use the existing outreach fixture explicitly; no real credentials or network.
    from app.campaigns.store import activate_local, authority
    from app.dashboard.product import initialize
    from app.models import CommunicationNotification, IncomingCommunication
    from app.outreach import execution_ledger as ledger
    from app.outreach.execution_models import Operation
    from sqlalchemy import delete, func, select
    from test_campaign_outreach import BUDGET, request, setup
    from test_controlled_outreach_executor import ACCOUNT, NOW, Provider
    from test_controlled_outreach_executor import db as outreach_db

    fixture = outreach_db.__wrapped__(monkeypatch)
    sessions = next(fixture)
    try:
        contacts = setup(sessions)
        request(sessions, contacts[0], "monitored-original")
        provider = Provider()
        ledger.dispatch(sessions, "monitored-original", provider.adapter(), clock=lambda: NOW)
        provider.client.close()
        initialize(sessions.kw["bind"])
        notification_id = "campaign-mail:" + monitoring.digest(
            [ACCOUNT.casefold(), "monitor-optout"]
        )
        with sessions.begin() as s:
            s.execute(
                delete(CommunicationNotification).where(
                    CommunicationNotification.id == notification_id
                )
            )
            s.execute(delete(IncomingCommunication).where(IncomingCommunication.account == ACCOUNT))
            m, _ = authority(s, BUDGET, "outreach", NOW)
            if "monitor" not in m.actions:
                m.actions.append("monitor")
            activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
        monkeypatch.setattr(monitoring, "BUDGET", BUDGET)
        monkeypatch.setattr(
            monitoring, "load_capability", lambda *a: SimpleNamespace(token="synthetic")
        )
        original = mail("synthetic-message", sender=ACCOUNT, labels=["SENT"])
        incoming = mail("monitor-optout", text="Stop emailing us.")
        original["threadId"] = incoming["threadId"] = "synthetic-thread"

        def transport(r):
            assert r.method == "GET"
            return httpx.Response(
                200,
                json={"id": "synthetic-thread", "messages": [original, incoming]}
                if "/threads/" in r.url.path
                else {},
            )

        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            cfg = {"outreach_package": {"account": ACCOUNT}, "client_json": "unused"}
            a = monitoring.run(sessions, sessions, cfg, client=client, clock=lambda: NOW)
            b = monitoring.run(sessions, sessions, cfg, client=client, clock=lambda: NOW)
        assert a["messages_created"] == 2 and b["messages_created"] == 0
        with sessions() as s:
            row = s.get(Operation, "monitored-original")
            assert row.status == "accepted" and row.data["monitoring"]["followup_stop"]
            assert not ledger.control(s, ACCOUNT).stopped
            assert (
                s.scalar(
                    select(func.count())
                    .select_from(CommunicationNotification)
                    .where(CommunicationNotification.id == notification_id)
                )
                == 1
            )
    finally:
        try:
            next(fixture)
        except StopIteration:
            pass
