import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.applications.domain import ApplicationError, Status
from app.applications.fixtures import scenario
from app.applications.service import Command, create_application, execute
from app.applications.sync import synchronize
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from app.main import create_app
from app.models import Application, ApplicationAttempt, ApplicationHistory, QueueInbox, QueueOutbox
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.integration


@pytest.fixture
def db(monkeypatch, settings):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL absent")
    parsed = make_url(url)
    assert parsed.database == "careerpilot_test" and parsed.host in {"127.0.0.1", "localhost"}
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DISCOVERY_API_KEY", settings.discovery_api_key.get_secret_value())
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE application_history, application_attempts, "
                "queue_outbox, queue_inbox, applications, inference_records"
            )
        )
        connection.execute(
            text("DELETE FROM budget_reservations WHERE budget_id = 'sandbox-product-preparation'")
        )
    yield sessionmaker(engine)
    engine.dispose()


class Run:
    def __init__(self, db):
        self.db = db
        self.now = datetime.now(UTC)
        self.data, self.preparation = scenario(self.now)
        with db.begin() as session:
            self.state = create_application(session, self.data, "create", self.now)

    def do(self, action, actor="manual", **kwargs):
        c = Command(
            event_id=kwargs.pop("event_id", str(uuid4())),
            expected_version=kwargs.pop("expected_version", self.state["version"]),
            actor=actor,
            action=action,
            **kwargs,
        )
        with self.db.begin() as session:
            self.state = execute(session, self.state["application_id"], c, self.now)
        return self.state

    def approve(self):
        self.do("transition", target="evaluating")
        self.do("prepare", actor="careerpilot", preparation=self.preparation)
        self.do("approve", package_hash=self.state["package_hash"])
        return self.state

    def claim(self):
        return self.do("claim", actor=self.state["owner"], package_hash=self.state["package_hash"])

    def receipt(self, kind="employer_receipt"):
        return {
            "application_id": self.state["application_id"],
            "attempt_id": self.state["attempt_id"],
            "kind": kind,
            "reference": "sandbox://evidence/receipt-1",
            "receipt_id": "test-receipt",
            "artifact_sha256": "a" * 64,
            "captured_at": self.now.isoformat(),
            "verified": True,
        }


def test_bear_queue_roundtrip_and_idempotency(db):
    run = Run(db)
    run.approve()
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    assert synchronize(db, adapter, run.now)["published"] >= 4
    row = json.loads(adapter.read("Queue")[1][-2])
    claim = Command(
        event_id="bear-claim",
        expected_version=row["version"],
        actor="bear",
        action="claim",
        package_hash=row["package_hash"],
    )
    adapter.append_event(row["application_id"], claim.model_dump(mode="json"))
    assert synchronize(db, adapter, run.now)["imported"] == 1
    run.state = json.loads(adapter.read("Queue")[1][-2])
    assert run.state["status"] == "processing" and run.state["attempt_id"]
    result = Command(
        event_id="bear-result",
        expected_version=run.state["version"],
        actor="bear",
        action="result",
        outcome="submitted",
        attempt_id=run.state["attempt_id"],
        evidence=run.receipt(),
    )
    adapter.append_event(row["application_id"], result.model_dump(mode="json"))
    assert synchronize(db, adapter, run.now)["imported"] == 1
    assert json.loads(adapter.read("Queue")[1][-2])["status"] == "submitted"
    assert synchronize(db, adapter, run.now)["imported"] == 0
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ApplicationAttempt)) == 1
        app = s.get(Application, row["application_id"])
        assert app.submitted_at is not None
        history = s.scalars(select(ApplicationHistory).order_by(ApplicationHistory.version)).all()
        assert [h.to_status for h in history] == [
            "discovered",
            "evaluating",
            "eligible",
            "prepared",
            "approved",
            "processing",
            "submitted",
        ]
    adapter.close()


def test_concurrent_create_and_cross_campaign_url_duplicates(db):
    now = datetime.now(UTC)
    data, _ = scenario(now)

    def create(i):
        try:
            with db.begin() as s:
                return create_application(s, data, f"create-{i}", now)
        except ApplicationError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, range(2)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert "duplicate_application" in results
    data.campaign_ref = "another-campaign"
    data.job_key = "sandbox:other-source:1"
    with pytest.raises(ApplicationError, match="duplicate_application"), db.begin() as s:
        create_application(s, data, "cross-campaign", now)


def test_concurrent_claims_and_wrong_owner(db):
    run = Run(db)
    run.approve()
    with pytest.raises(ApplicationError, match="owner_mismatch"):
        run.do("claim", actor="careerpilot", package_hash=run.state["package_hash"])

    def claim(i):
        c = Command(
            event_id=f"claim-{i}",
            expected_version=run.state["version"],
            actor="bear",
            action="claim",
            package_hash=run.state["package_hash"],
        )
        try:
            with db.begin() as s:
                return execute(s, run.state["application_id"], c, run.now)
        except ApplicationError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, range(2)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert "stale_version" in results


def test_replay_payload_mismatch_and_atomic_rollback(db):
    run = Run(db)
    c = Command(
        event_id="evaluate",
        expected_version=1,
        actor="manual",
        action="transition",
        target="evaluating",
    )
    with db.begin() as s:
        first = execute(s, run.state["application_id"], c, run.now)
    with db.begin() as s:
        assert execute(s, run.state["application_id"], c, run.now) == first
    c.target = Status.CLOSED
    with pytest.raises(ApplicationError, match="idempotency_key_reused"), db.begin() as s:
        execute(s, run.state["application_id"], c, run.now)
    with pytest.raises(RuntimeError), db.begin() as s:
        execute(
            s,
            run.state["application_id"],
            Command(
                event_id="rollback",
                expected_version=2,
                actor="manual",
                action="transition",
                target="blocked",
                reason="simulated_blocker",
            ),
            run.now,
        )
        raise RuntimeError("rollback")
    with db() as s:
        assert s.get(Application, run.state["application_id"]).status == "evaluating"
        assert s.get(QueueOutbox, "rollback") is None
        assert s.get(ApplicationHistory, "rollback") is None


@pytest.mark.parametrize("bad_evidence", ["missing", "unverified", "wrong_attempt", "future"])
def test_uncertain_results_cannot_retry(db, bad_evidence):
    run = Run(db)
    run.approve()
    run.claim()
    evidence = run.receipt()
    if bad_evidence == "missing":
        evidence = None
    if bad_evidence == "unverified":
        evidence["verified"] = False
    if bad_evidence == "wrong_attempt":
        evidence["attempt_id"] = "different"
    if bad_evidence == "future":
        evidence["captured_at"] = (run.now + timedelta(days=1)).isoformat()
    run.do(
        "result",
        actor="bear",
        attempt_id=run.state["attempt_id"],
        outcome="submitted",
        evidence=evidence,
    )
    assert run.state["status"] == "needs_verification"
    with pytest.raises(ApplicationError):
        run.claim()
    with pytest.raises(ApplicationError):
        run.do("transition", target="evaluating")
    with pytest.raises(ApplicationError):
        run.do("assign", owner="careerpilot")
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ApplicationAttempt)) == 1


def test_expired_claim_needs_manual_evidence_before_retry(db):
    run = Run(db)
    run.approve()
    run.claim()
    attempt_id = run.state["attempt_id"]
    run.now += timedelta(minutes=16)
    run.do("expire", actor="careerpilot", attempt_id=attempt_id)
    assert run.state["status"] == "needs_verification"
    with pytest.raises(ApplicationError):
        run.do(
            "result",
            actor="bear",
            attempt_id=attempt_id,
            outcome="submitted",
            evidence=run.receipt(),
        )
    run.do(
        "resolve",
        attempt_id=attempt_id,
        outcome="failed",
        evidence=run.receipt("verified_not_submitted"),
    )
    assert run.state["status"] == "failed"
    with pytest.raises(ApplicationError):
        run.claim()
    run.do("transition", target="evaluating", reason="manual_retry_review")
    run.do("prepare", actor="careerpilot", preparation=run.preparation)
    run.do("approve", package_hash=run.state["package_hash"])
    run.claim()
    assert run.state["attempt_id"] != attempt_id


def test_late_receipt_can_be_manually_reconciled(db):
    run = Run(db)
    run.approve()
    run.claim()
    attempt_id = run.state["attempt_id"]
    run.now += timedelta(minutes=16)
    evidence = run.receipt()
    run.do("result", actor="bear", attempt_id=attempt_id, outcome="submitted", evidence=evidence)
    assert run.state["status"] == "needs_verification"
    run.do("resolve", attempt_id=attempt_id, outcome="submitted", evidence=evidence)
    assert run.state["status"] == "submitted"


@pytest.mark.parametrize("failure", ["failed", "blocked"])
def test_confirmed_no_submission_failures_require_manual_recovery(db, failure):
    run = Run(db)
    run.approve()
    run.claim()
    run.do(
        "result",
        actor="bear",
        attempt_id=run.state["attempt_id"],
        outcome=failure,
        confirmed_no_submission=True,
        reason="simulated_form_unavailable",
    )
    assert run.state["status"] == failure and run.state["blockers"]
    with pytest.raises(ApplicationError):
        run.claim()
    with pytest.raises(ApplicationError):
        run.do("transition", actor="bear", target="evaluating")


@pytest.mark.parametrize("owner", ["bear", "careerpilot", "manual"])
def test_explicit_sandbox_ownership(db, owner):
    run = Run(db)
    run.do("assign", owner=owner)
    run.approve()
    run.claim()
    assert run.state["owner"] == owner and run.state["mode"] == "sandbox"


def test_expired_or_changed_package_cannot_be_claimed(db):
    run = Run(db)
    run.approve()
    run.now += timedelta(hours=25)
    with pytest.raises(ApplicationError, match="approved_package_required"):
        run.claim()
    run.now -= timedelta(hours=25)
    with db.begin() as s:
        app = s.get(Application, run.state["application_id"])
        app.package = {**app.package, "input_hash": "tampered"}
    with pytest.raises(ApplicationError, match="approved_package_required"):
        run.claim()


@pytest.mark.parametrize("fault", ["fail_before_write", "lose_ack"])
def test_sync_retries_messages_without_repeating_application(db, fault):
    run = Run(db)
    run.approve()
    transport = MockSheetsTransport()
    adapter = SheetsQueueAdapter(transport)
    setattr(transport, fault, True)
    assert synchronize(db, adapter, run.now)["pending"] > 0
    assert synchronize(db, adapter, run.now)["pending"] == 0
    assert len(adapter.read("Queue")) == 2
    with db() as s:
        assert s.scalar(select(func.count()).select_from(Application)) == 1
    adapter.close()


def test_sheet_conflicts_preserve_both_sides_and_stale_events_are_durable(db):
    run = Run(db)
    run.approve()
    transport = MockSheetsTransport()
    adapter = SheetsQueueAdapter(transport)
    synchronize(db, adapter, run.now)
    transport.tabs["Queue"][1][2] = "careerpilot"  # Unauthorized owner cell edit.
    run.claim()
    assert synchronize(db, adapter, run.now)["pending"] == 1
    assert transport.tabs["Queue"][1][2] == "careerpilot"  # Conflict was not overwritten.
    stale = Command(
        event_id="stale",
        expected_version=1,
        actor="bear",
        action="claim",
        package_hash=run.state["package_hash"],
    )
    adapter.append_event(run.state["application_id"], stale.model_dump(mode="json"))
    assert synchronize(db, adapter, run.now)["conflicts"] == 1
    with db() as s:
        assert s.get(QueueInbox, "stale").error_code == "stale_version"
        assert s.get(Application, run.state["application_id"]).owner == "bear"
    adapter.close()


def test_database_constraints_and_api_guardrails(db, settings):
    run = Run(db)
    with pytest.raises(IntegrityError), db.begin() as s:
        s.execute(text("UPDATE applications SET mode='live'"))
    with TestClient(create_app(settings, engine=db.kw["bind"])) as client:
        assert client.get("/sandbox/applications").status_code == 401
        headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
        response = client.get(
            "/sandbox/applications/" + run.state["application_id"], headers=headers
        )
        assert response.status_code == 200 and len(response.json()["history"]) == 1
        assert (
            len(
                client.get(
                    "/sandbox/applications?status=discovered&owner=bear", headers=headers
                ).json()
            )
            == 1
        )
        assert client.get("/sandbox/applications?status=submitted", headers=headers).json() == []
        assert len(client.get("/sandbox/queue/pending", headers=headers).json()) == 1
        assert (
            client.post(
                "/sandbox/applications",
                headers=headers,
                json={
                    "event_id": "live",
                    "application": {**run.data.model_dump(mode="json"), "mode": "live"},
                },
            ).status_code
            == 422
        )
        assert client.post("/sandbox/queue/sync", headers=headers).status_code == 200


def test_reordered_rows_and_changed_event_payloads(db):
    run = Run(db)
    run.approve()
    data, p = scenario(run.now)
    data.candidate_ref = "sandbox-second"
    with db.begin() as s:
        other = create_application(s, data, "second", run.now)
    transport = MockSheetsTransport()
    adapter = SheetsQueueAdapter(transport)
    synchronize(db, adapter, run.now)
    transport.tabs["Queue"][1:] = list(reversed(transport.tabs["Queue"][1:]))
    claim = Command(
        event_id="same-event",
        expected_version=run.state["version"],
        actor="bear",
        action="claim",
        package_hash=run.state["package_hash"],
    )
    adapter.append_event(run.state["application_id"], claim.model_dump(mode="json"))
    assert synchronize(db, adapter, run.now)["imported"] == 1
    states = {r[0]: json.loads(r[-2]) for r in adapter.read("Queue")[1:]}
    assert states[run.state["application_id"]]["status"] == "processing"
    assert states[other["application_id"]]["status"] == "discovered"
    changed = claim.model_dump(mode="json")
    changed["actor"] = "careerpilot"
    adapter.append_event(run.state["application_id"], changed)
    assert synchronize(db, adapter, run.now)["conflicts"] == 1
    with db() as s:
        assert s.scalar(select(func.count()).select_from(ApplicationAttempt)) == 1
        assert s.scalar(
            select(QueueInbox.error_code).where(QueueInbox.error_code == "event_payload_changed")
        )
    adapter.close()


def test_receipt_survives_later_status_synchronization(db):
    run = Run(db)
    run.approve()
    run.claim()
    receipt = run.receipt()
    run.do(
        "result",
        actor="bear",
        attempt_id=run.state["attempt_id"],
        outcome="submitted",
        evidence=receipt,
    )
    for status in ("assessment", "interview", "offer", "closed"):
        run.do("transition", target=status)
        assert run.state["submission_evidence"]["receipt_id"] == receipt["receipt_id"]
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    synchronize(db, adapter, run.now)
    assert json.loads(adapter.read("Queue")[1][-2])["submission_evidence"]["verified"]
    adapter.close()


def test_changed_preparation_requires_new_hash_approval(db):
    run = Run(db)
    run.approve()
    old_hash = run.state["package_hash"]
    run.do("transition", target="evaluating")
    run.preparation.family = "ai"
    run.do("prepare", actor="careerpilot", preparation=run.preparation)
    assert run.state["package_hash"] != old_hash
    with pytest.raises(ApplicationError, match="package_not_approvable"):
        run.do("approve", package_hash=old_hash)
    run.do("approve", package_hash=run.state["package_hash"])
    assert run.state["resume_version"] == "ai-fixture-v1"


def test_migration_roundtrip_preserves_discovery_schema_and_rows(db):
    with db() as s:
        before = s.execute(text("SELECT count(*) FROM jobs")).scalar()
    command.downgrade(Config("alembic.ini"), "0001")
    with db() as s:
        assert s.execute(text("SELECT count(*) FROM jobs")).scalar() == before
    command.upgrade(Config("alembic.ini"), "head")
    command.check(Config("alembic.ini"))


def test_package_blockers_and_negative_eligibility_persist(db):
    run = Run(db)
    run.do("transition", target="evaluating")
    run.preparation.job.paid = False
    run.do("prepare", actor="careerpilot", preparation=run.preparation)
    assert run.state["status"] == "ineligible"
    with pytest.raises(ApplicationError):
        run.do("approve", package_hash=run.state["package_hash"])
    run.do("transition", target="evaluating")
    run.preparation.job.paid = None
    run.do("prepare", actor="careerpilot", preparation=run.preparation)
    assert run.state["status"] == "needs_information" and run.state["blockers"]
