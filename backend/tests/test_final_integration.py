"""Connected synthetic workflow on disposable PostgreSQL; never real submissions."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from app.adapters.greenhouse import GreenhouseAdapter
from app.applications.budgets import Limits, bind, configure, reserve
from app.applications.domain import ApplicationError
from app.applications.fixtures import scenario
from app.applications.service import Command, create_application, execute
from app.applications.sync import synchronize
from app.core.config import SourceConfig
from app.integrations.gmail_sandbox import GmailAdapter, MockGmailTransport
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from app.models import (
    Application,
    ApplicationAttempt,
    ApplicationHistory,
    BudgetReservation,
    CommunicationNotification,
    IncomingCommunication,
    Job,
    QueueOutbox,
)
from app.outreach.fixtures import MockCommunicationProvider
from app.outreach.responses import bind_application, ingest
from app.repositories.jobs import JobRepository
from app.services.discovery import discover
from sqlalchemy import func, select, text
from test_outreach import message
from test_outreach_postgres import db  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture
def clean(db):  # noqa: F811
    with db.begin() as s:
        s.execute(
            text(
                "TRUNCATE application_history, application_attempts, queue_outbox, queue_inbox, "
                "applications, budget_reservations, budget_bindings, campaign_budgets, "
                "jobs, discovery_runs"
            )
        )
    return db


def prepared(sessions, settings):
    now = datetime.now(UTC)
    data, prep = scenario(now)
    key = uuid4().hex
    data.candidate_ref = "sandbox-e2e-" + key
    data.campaign_ref = "sandbox-e2e-" + key
    prep.bundle["candidate"]["candidate_ref"] = data.candidate_ref
    prep.bundle["campaign"]["campaign_id"] = data.campaign_ref
    # Genuine adapter/service path, with a strictly in-memory HTTP response.
    payload = {
        "jobs": [
            {
                "id": 991,
                "title": data.title,
                "content": prep.job.description,
                "location": {"name": "Remote India"},
                "absolute_url": data.application_url,
            }
        ]
    }
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=payload))
    source = SourceConfig(
        id="e2e-" + key,
        board="synthetic-" + key,
        company=data.company,
        mode="live",
        adapter="greenhouse",
    )
    with httpx.Client(transport=transport) as client:
        adapter = GreenhouseAdapter(settings, client)
        result = discover(source, adapter, sessions, settings)
        assert result.inserted == 1
        batch = adapter.fetch(source)
    with sessions.begin() as s:
        assert JobRepository(s).upsert(batch.jobs) == (0, 1)
        job = s.scalar(select(Job))
        assert job.application_url == data.application_url
        # Human-reviewed normalization is explicit fixture input, not LLM extraction.
        assert job.description == prep.job.description
        data.job_key = "sandbox:greenhouse:" + job.external_id
        prep.job.job_ref = data.job_key
        state = create_application(s, data, "e2e-create", now)
        configure(s, data.campaign_ref, Limits(submission=1), now=now)
        bind(s, data.campaign_ref, data.campaign_ref)

    def do(action, **kw):
        nonlocal state
        cmd = Command(
            event_id="e2e-" + uuid4().hex,
            actor=kw.pop("actor", "manual"),
            expected_version=state["version"],
            action=action,
            **kw,
        )
        with sessions.begin() as s:
            state = execute(s, state["application_id"], cmd, now)
        return state

    do("transition", target="evaluating")
    do("prepare", actor="careerpilot", preparation=prep)
    with sessions() as s:
        package = s.get(Application, state["application_id"]).package
    assert state["status"] == "prepared" and package["eligibility"] == "eligible"
    assert package["score"] >= 80 and package["resume"]["family"] == "sde"
    do("assign", owner="bear")  # Ownership must precede approval; changing it invalidates approval.
    do("approve", package_hash=state["package_hash"])
    return state, data, now


def queue_state(adapter):
    return json.loads(adapter.read("Queue")[1][-2])


def claim_event(state, event_id="e2e-bear-claim"):
    return Command(
        event_id=event_id,
        expected_version=state["version"],
        actor="bear",
        action="claim",
        package_hash=state["package_hash"],
    )


def evidence(state, now):
    return {
        "application_id": state["application_id"],
        "attempt_id": state["attempt_id"],
        "kind": "employer_receipt",
        "reference": "sandbox://evidence/e2e-simulated",
        "receipt_id": "synthetic-not-real",
        "artifact_sha256": "a" * 64,
        "captured_at": now.isoformat(),
        "verified": True,
        "simulated": True,
    }


@pytest.mark.parametrize("outcome", ["submitted", "uncertain", "failed", "expired"])
def test_connected_pipeline_success_and_failure(clean, settings, outcome):
    sessions = clean
    state, data, now = prepared(sessions, settings)
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    assert synchronize(sessions, adapter, now)["pending"] == 0
    adapter.append_event(state["application_id"], claim_event(state).model_dump(mode="json"))
    assert synchronize(sessions, adapter, now)["imported"] == 1
    state = queue_state(adapter)
    assert state["owner"] == "bear" and state["status"] == "processing"
    event = Command(
        event_id="e2e-bear-result",
        expected_version=state["version"],
        actor="bear",
        action="result",
        attempt_id=state["attempt_id"],
        outcome="submitted" if outcome == "expired" else outcome,
        evidence=evidence(state, now) if outcome in {"submitted", "expired"} else None,
        confirmed_no_submission=outcome == "failed",
        reason="synthetic_failure" if outcome == "failed" else "",
    )
    adapter.append_event(state["application_id"], event.model_dump(mode="json"))
    when = now + timedelta(minutes=16) if outcome == "expired" else now
    assert synchronize(sessions, adapter, when)["imported"] == 1
    final = queue_state(adapter)
    expected = "needs_verification" if outcome in {"expired", "uncertain"} else outcome
    assert final["status"] == expected
    with sessions() as s:
        counts = (
            s.scalar(select(func.count()).select_from(ApplicationHistory)),
            s.scalar(select(func.count()).select_from(ApplicationAttempt)),
            s.scalar(select(func.count()).select_from(BudgetReservation)),
        )
        assert counts[1:] == (1, 3)
        reservation = s.scalar(
            select(BudgetReservation).where(BudgetReservation.kind == "submission")
        )
        assert reservation.status == (
            "uncertain"
            if expected == "needs_verification"
            else "confirmed"
            if outcome == "submitted"
            else "failed"
        )
        assert (
            s.scalar(
                select(func.count())
                .select_from(QueueOutbox)
                .where(QueueOutbox.delivered.is_(False))
            )
            == 0
        )
    assert synchronize(sessions, adapter, when)["imported"] == 0
    with sessions() as s:
        assert counts == (
            s.scalar(select(func.count()).select_from(ApplicationHistory)),
            s.scalar(select(func.count()).select_from(ApplicationAttempt)),
            s.scalar(select(func.count()).select_from(BudgetReservation)),
        )
    with pytest.raises(ApplicationError, match="duplicate_application"), sessions.begin() as s:
        create_application(s, data, "duplicate-other-campaign", now)
    if outcome != "failed":
        with pytest.raises(ApplicationError, match="budget_exhausted"), sessions.begin() as s:
            reserve(s, data.campaign_ref, "submission", "sandbox:new-work", "bear", when)
    if expected == "needs_verification":
        with pytest.raises(ApplicationError), sessions.begin() as s:
            execute(s, state["application_id"], claim_event(final, "e2e-no-retry"), when)
    gmail = GmailAdapter(MockGmailTransport())
    msg = message("Interview invitation", key="sandbox-e2e-message", thread="sandbox-e2e-thread")
    with sessions.begin() as s:
        bind_application(
            s,
            gmail.account,
            msg.threadId,
            msg.sender,
            state["application_id"],
            "sandbox-manual-review",
            "manual",
        )
        response = ingest(s, gmail.account, msg, MockCommunicationProvider(), now)
        assert response["classification"]["category"] == "interview"
        assert response["classification"]["association"] == "verified_thread_sender"
    with sessions.begin() as s:
        assert not ingest(s, gmail.account, msg, MockCommunicationProvider(), now)["created"]
        assert s.scalar(select(func.count()).select_from(IncomingCommunication)) == 1
        assert s.scalar(select(func.count()).select_from(CommunicationNotification)) == 1
        assert s.get(Application, state["application_id"]).status == expected
    assert not gmail.transport.sent  # Notifications are prepared only; never dispatched.
    gmail.close()
    adapter.close()


def test_concurrent_claim_then_manipulated_event_cannot_bypass_owner(clean, settings):
    state, _, now = prepared(clean, settings)

    def work(i):
        try:
            with clean.begin() as s:
                return execute(
                    s, state["application_id"], claim_event(state, "racing-" + str(i)), now
                )
        except ApplicationError as e:
            return str(e)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(work, range(4)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert results.count("stale_version") == 3
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    synchronize(clean, adapter, now)
    current = queue_state(adapter)
    forged = Command(
        event_id="forged",
        expected_version=current["version"],
        actor="careerpilot",
        action="result",
        outcome="submitted",
        attempt_id=current["attempt_id"],
        evidence=evidence(current, now),
    )
    adapter.append_event(current["application_id"], forged.model_dump(mode="json"))
    assert synchronize(clean, adapter, now)["conflicts"] == 1
    assert queue_state(adapter)["status"] == "processing"
    adapter.close()


def test_new_worker_process_recovers_committed_outbox_after_lost_ack(clean, settings):
    state, _, now = prepared(clean, settings)
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    adapter.transport.lose_ack = True
    assert synchronize(clean, adapter, now)["pending"] > 0
    # A new Python worker reads durable DB state. No Docker/service restart.
    program = """
import os,json
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.integrations.sheets_sandbox import SheetsQueueAdapter,MockSheetsTransport
from app.applications.sync import synchronize
u=make_url(os.environ['TEST_DATABASE_URL'])
assert u.database=='careerpilot_test' and u.host in {'localhost','127.0.0.1'}
e=create_engine(u,hide_parameters=True)
t=MockSheetsTransport(); t.tabs=json.loads(os.environ['SYNTHETIC_REMOTE_TABS'])
a=SheetsQueueAdapter(t)
r=synchronize(sessionmaker(e),a)
assert r['pending']==0
print(json.dumps({'recovered':True,'state':json.loads(a.read('Queue')[1][-2])['status']}))
a.close(); e.dispose()
"""
    env = {
        **os.environ,
        "PYTHONPATH": str(__import__("pathlib").Path.cwd() / "backend"),
        "SYNTHETIC_REMOTE_TABS": json.dumps(adapter.transport.tabs),
    }
    result = subprocess.run(
        [sys.executable, "-c", program], env=env, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, "synthetic_recovery_process_failed"
    assert json.loads(result.stdout) == {"recovered": True, "state": "approved"}
    with clean() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(QueueOutbox)
                .where(QueueOutbox.delivered.is_(False))
            )
            == 0
        )
        assert s.get(Application, state["application_id"]).status == "approved"
    adapter.close()
