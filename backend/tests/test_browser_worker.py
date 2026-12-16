"""Real PostgreSQL + local Chromium. Never a production database or employer portal."""

import hashlib
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command as migrate
from alembic.config import Config
from app.applications.budgets import Limits, bind, configure, reserve, usage
from app.applications.domain import ApplicationError
from app.applications.preparation import Package
from app.applications.service import Command, execute
from app.applications.sync import synchronize
from app.browser.control import control, isolated, set_stop
from app.browser.fixtures import resume_bytes
from app.browser.local import LocalBrowser, questions_for
from app.browser.worker import effect_guard, enqueue, finish, recover, run_once, start, status
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from app.models import (
    Application,
    ApplicationAttempt,
    ApplicationHistory,
    BudgetReservation,
    QueueOutbox,
)
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from test_application_postgres import Run, db  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.browser]


@pytest.fixture
def browser_db(db, monkeypatch):  # noqa: F811
    engine = db.kw["bind"]
    monkeypatch.setenv(
        "BROWSER_TEST_DATABASE_URL", engine.url.render_as_string(hide_password=False)
    )
    migrate.upgrade(Config("browser_alembic.ini"), "head")
    with db.begin() as s:
        s.execute(
            text(
                "TRUNCATE browser_local.control, budget_reservations, "
                "budget_bindings, campaign_budgets"
            )
        )
        assert control(s).stopped
        set_stop(s, False, 1, reason="local_test_resume")
    yield db
    with db.begin() as s:
        s.execute(text("TRUNCATE budget_reservations, budget_bindings, campaign_budgets"))
        c = control(s)
        set_stop(s, True, c.generation, reason="operator_stop")


class Harness(Run):
    def __init__(self, db, portal="greenhouse", *, owner="careerpilot", limit=30, bind_policy=True):  # noqa: F811
        super().__init__(db)
        self.portal = portal
        self.job_id = "browser:" + uuid4().hex
        self.budget = "sandbox-browser-" + uuid4().hex
        with db.begin() as s:
            configure(s, self.budget, Limits(submission=limit))
            if bind_policy:
                bind(s, self.data.campaign_ref, self.budget)
        self.do("assign", owner=owner)
        with LocalBrowser(portal) as browser:
            self.preparation.questions = questions_for(browser.schema())
        self.preparation.resumes = [
            r.model_copy(update={"sha256": hashlib.sha256(resume_bytes(r.family)).hexdigest()})
            for r in self.preparation.resumes
        ]
        self.approve()
        with db() as s, LocalBrowser(portal) as browser:
            p = Package.model_validate(s.get(Application, self.state["application_id"]).package)
            self.preview = browser.package_preview(p)

    def queue(self, **kw):
        with self.db.begin() as s:
            return enqueue(
                s,
                self.state["application_id"],
                kw.pop("expected_version", self.state["version"]),
                kw.pop("package_hash", self.state["package_hash"]),
                kw.pop("preview", self.preview),
                kw.pop("preview_hash", self.preview["preview_sha256"]),
                kw.pop("job_id", self.job_id),
                now=self.now,
                **kw,
            )

    def rows(self):
        with self.db() as s:
            return {
                "application": s.get(Application, self.state["application_id"]),
                "attempts": s.scalars(select(ApplicationAttempt)).all(),
                "reservations": s.scalars(
                    select(BudgetReservation).where(BudgetReservation.kind == "submission")
                ).all(),
                "job": s.get(QueueOutbox, self.job_id),
            }


@pytest.mark.parametrize("portal", ["greenhouse", "lever", "ashby"])
def test_real_browser_worker_persists_bound_preview_and_never_submission(browser_db, portal):
    h = Harness(browser_db, portal)
    h.queue()
    r = run_once(browser_db)
    assert r["kind"] == "preview_complete" and r["submission_attempts"] == 0
    assert r["preview"] == h.preview
    assert r["evidence_class"] == "synthetic_preview_only" and r["employer_evidence"] is None
    rows = h.rows()
    assert rows["application"].status == "blocked" and rows["application"].submitted_at is None
    assert rows["attempts"][0].evidence is None
    assert rows["reservations"][0].status == "failed"  # Conservative attempted-work accounting.
    assert rows["job"].attempts == 1 and rows["job"].delivered
    assert run_once(browser_db) is None
    with browser_db() as s:
        assert s.scalar(text("SELECT version_num FROM public.alembic_version")) == "0005"
        assert (
            s.scalar(text("SELECT version_num FROM browser_local.alembic_version"))
            == "browser_0002"
        )


def test_enqueue_and_concurrent_claim_replay(browser_db):
    h = Harness(browser_db)
    with ThreadPoolExecutor(max_workers=4) as pool:
        queued = list(pool.map(lambda _: h.queue(), range(4)))
    assert len({r["attempt_id"] for r in queued}) == 1
    with ThreadPoolExecutor(max_workers=4) as pool:
        claims = list(pool.map(lambda _: start(browser_db), range(4)))
    assert sum(r is not None for r in claims) == 1
    rows = h.rows()
    assert len(rows["attempts"]) == len(rows["reservations"]) == rows["job"].attempts == 1


def test_different_jobs_cannot_claim_same_application(browser_db):
    h = Harness(browser_db)

    def submit(i):
        try:
            return h.queue(job_id=f"browser:job{i}")
        except ApplicationError as e:
            return str(e)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert "stale_version" in results


def test_bear_and_browser_cannot_share_claim_or_ownership(browser_db):
    h = Harness(browser_db, owner="bear")
    with pytest.raises(ApplicationError, match="owner_mismatch"):
        h.queue()
    h.do("transition", target="evaluating")
    h.do("assign", owner="careerpilot")
    h.do("prepare", actor="careerpilot", preparation=h.preparation)
    h.do("approve", package_hash=h.state["package_hash"])
    with browser_db() as s, LocalBrowser(h.portal) as b:
        h.preview = b.package_preview(
            Package.model_validate(s.get(Application, h.state["application_id"]).package)
        )
    h.queue()
    with browser_db() as s:
        version = s.get(Application, h.state["application_id"]).version
    with pytest.raises(ApplicationError, match="owner_mismatch"):
        h.do("claim", actor="bear", expected_version=version, package_hash=h.state["package_hash"])
    with pytest.raises(ApplicationError, match="ownership_change_not_allowed"):
        h.do("assign", owner="bear", expected_version=version)


@pytest.mark.parametrize(
    "bad", ["package", "preview_hash", "preview_body", "version", "asset", "expired"]
)
def test_approval_and_asset_tampering_rejected(browser_db, bad):
    h = Harness(browser_db)
    args = {}
    if bad == "package":
        args["package_hash"] = "0" * 64
    elif bad == "preview_hash":
        args["preview_hash"] = "0" * 64
    elif bad == "preview_body":
        p = deepcopy(h.preview)
        p["package"]["answers"][0]["text"] = "Unapproved"
        args["preview"] = p
    elif bad == "version":
        args["expected_version"] = 1
    else:
        with browser_db.begin() as s:
            app = s.get(Application, h.state["application_id"])
            p = deepcopy(app.package)
            if bad == "asset":
                p["resume"]["sha256"] = "0" * 64
            else:
                p["expires_at"] = (h.now - timedelta(seconds=1)).isoformat()
            app.package = p
    with pytest.raises(ApplicationError):
        h.queue(**args)
    assert not h.rows()["attempts"] and not h.rows()["reservations"]


@pytest.mark.parametrize("change", ["package", "version", "owner", "job"])
def test_dispatch_revalidates_current_state(browser_db, change):
    h = Harness(browser_db)
    h.queue()
    with browser_db.begin() as s:
        app = s.get(Application, h.state["application_id"])
        if change == "package":
            app.package = {**app.package, "package_hash": "0" * 64}
        elif change == "version":
            app.version += 1
        elif change == "owner":
            app.owner = "bear"
        else:
            row = s.get(QueueOutbox, h.job_id)
            data = deepcopy(row.payload)
            data["request"]["gate"] = "authentication"
            row.payload = data
    with pytest.raises(ApplicationError):
        start(browser_db)
    assert h.rows()["job"].attempts == 0


@pytest.mark.parametrize(
    "gate", ["captcha", "otp", "authentication", "assessment", "unsupported", "questions"]
)
def test_manual_gates_persist_without_receipts(browser_db, gate):
    h = Harness(browser_db)
    h.queue(gate="none" if gate == "questions" else gate, manual=gate == "questions")
    r = run_once(browser_db)
    assert r["kind"] == "manual_required"
    assert r["application_status"] == "blocked" and r["employer_evidence"] is None
    assert start(browser_db) is None


def test_missing_budget_and_exhausted_shared_capacity_fail_closed(browser_db):
    h = Harness(browser_db, bind_policy=False)
    with pytest.raises(ApplicationError, match="browser_shared_budget_required"):
        h.queue()
    with browser_db.begin() as s:
        bind(s, h.data.campaign_ref, h.budget)
        configure(s, h.budget, Limits(submission=1), expected_version=1)
        reserve(s, h.budget, "submission", "other-owner-pending", "bear", h.now)
    with pytest.raises(ApplicationError, match="campaign_budget_exhausted"):
        h.queue()
    assert not h.rows()["attempts"]


def test_enqueue_transaction_rollback_has_no_partial_intent(browser_db):
    h = Harness(browser_db)
    with pytest.raises(RuntimeError), browser_db.begin() as s:
        enqueue(
            s,
            h.state["application_id"],
            h.state["version"],
            h.state["package_hash"],
            h.preview,
            h.preview["preview_sha256"],
            h.job_id,
        )
        raise RuntimeError("abort")
    rows = h.rows()
    assert rows["job"] is None and not rows["attempts"] and not rows["reservations"]
    assert rows["application"].status == "approved"


def test_browser_outbox_is_never_consumed_by_sheets(browser_db):
    h = Harness(browser_db)
    h.queue()
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    try:
        assert synchronize(browser_db, adapter)["published"] == 0
        adapter.append_event(
            h.state["application_id"],
            Command(
                event_id="forged-sheet-result",
                expected_version=h.state["version"] + 1,
                actor="careerpilot",
                action="result",
                attempt_id=h.rows()["attempts"][0].id,
                outcome="blocked",
                confirmed_no_submission=True,
                reason="spoof",
            ).model_dump(mode="json"),
        )
        assert synchronize(browser_db, adapter)["conflicts"] == 1
        assert not h.rows()["job"].delivered
    finally:
        adapter.close()


@pytest.mark.parametrize("started", [True, False])
def test_expired_lease_recovery_retains_capacity_and_never_retries(browser_db, started):
    h = Harness(browser_db)
    h.queue()
    if started:
        work = start(browser_db)
    future = h.now + timedelta(minutes=16)
    assert recover(browser_db, now=future) == 1
    assert recover(browser_db, now=future) == 0
    rows = h.rows()
    assert rows["application"].status == "needs_verification"
    assert rows["reservations"][0].status == "uncertain"
    assert start(browser_db) is None
    if started:
        with pytest.raises(ApplicationError, match="browser_worker_fenced"):
            with effect_guard(browser_db, h.job_id, work["token"]):
                pytest.fail("fenced worker ran")
    with browser_db() as s:
        assert usage(s, h.budget, "submission", "2027-01-01") == 1


def test_persistent_stop_blocks_enqueue_dispatch_and_old_generations(browser_db):
    h = Harness(browser_db)
    with browser_db.begin() as s:
        set_stop(s, True, control(s).generation, reason="operator_stop")
    with pytest.raises(ApplicationError, match="browser_stopped"):
        h.queue()
    with browser_db.begin() as s:
        set_stop(s, False, control(s).generation, reason="local_test_resume")
    h.queue()
    with browser_db.begin() as s:
        set_stop(s, True, control(s).generation, reason="operator_stop")
    # Independent connection/session factory sees persistent state.
    engine = create_engine(browser_db.kw["bind"].url)
    try:
        assert status(sessionmaker(engine))["stopped"]
        with pytest.raises(ApplicationError, match="browser_stopped"):
            start(sessionmaker(engine))
    finally:
        engine.dispose()
    with browser_db.begin() as s:
        set_stop(s, False, control(s).generation, reason="local_test_resume")
    with pytest.raises(ApplicationError, match="browser_control_fenced"):
        start(browser_db)


def test_stop_between_preview_and_fill_prevents_mutation(browser_db, monkeypatch):
    h = Harness(browser_db)
    h.queue()
    original = LocalBrowser.fill_preview

    def stopped(browser, *args, **kw):
        with browser_db.begin() as s:
            set_stop(s, True, control(s).generation, reason="operator_stop")
        try:
            return original(browser, *args, **kw)
        finally:
            assert browser.page.locator("#name").input_value() == ""
            assert browser.page.locator("#resume").evaluate("e=>e.files.length") == 0

    monkeypatch.setattr(LocalBrowser, "fill_preview", stopped)
    assert run_once(browser_db)["kind"] == "uncertain"
    assert h.rows()["reservations"][0].status == "uncertain"


def test_stop_serializes_with_bounded_inflight_action(browser_db):
    h = Harness(browser_db)
    h.queue()
    work = start(browser_db)
    entered, release, stopping, stopped = (threading.Event() for _ in range(4))

    def action():
        with effect_guard(browser_db, h.job_id, work["token"]):
            entered.set()
            assert release.wait(10)

    def stop():
        stopping.set()
        with browser_db.begin() as s:
            set_stop(s, True, control(s).generation, reason="operator_stop")
        stopped.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(action)
        assert entered.wait(10)
        b = pool.submit(stop)
        assert stopping.wait(10) and not stopped.wait(0.1)
        release.set()
        a.result(timeout=10)
        b.result(timeout=10)
    with pytest.raises(ApplicationError, match="browser_stopped"):
        with effect_guard(browser_db, h.job_id, work["token"]):
            pytest.fail("action after STOP")


@pytest.mark.parametrize("failure", ["timeout", "network", "interruption", "lost_ack"])
def test_failures_and_interruption_preserve_uncertain_intent(browser_db, monkeypatch, failure):
    import app.browser.worker as worker

    h = Harness(browser_db)
    h.queue()
    if failure == "lost_ack":
        monkeypatch.setattr(
            worker, "finish", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down"))
        )
        with pytest.raises(RuntimeError):
            run_once(browser_db)
    else:

        def fail(*args, **kw):
            if failure == "interruption":
                raise KeyboardInterrupt()
            raise TimeoutError() if failure == "timeout" else ConnectionError("sensitive text")

        monkeypatch.setattr(LocalBrowser, "fill_preview", fail)
        if failure == "interruption":
            with pytest.raises(KeyboardInterrupt):
                run_once(browser_db)
        else:
            assert run_once(browser_db)["kind"] == "uncertain"
    recover(browser_db, now=h.now + timedelta(minutes=16))
    rows = h.rows()
    assert rows["job"].attempts == 1
    assert rows["application"].status == "needs_verification"
    assert rows["reservations"][0].status == "uncertain"
    assert "sensitive text" not in str(rows["job"].payload)
    assert start(browser_db) is None


def test_actual_process_death_after_committed_dispatch_and_restart_recovery(browser_db):
    h = Harness(browser_db)
    h.queue()
    env = {**os.environ, "PYTHONPATH": "backend"}
    code = """
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import app.browser.worker as worker
engine=create_engine(os.environ['BROWSER_TEST_DATABASE_URL'])
# Die after real local browser filling and cleanup, before acknowledging its result.
worker.finish=lambda *args, **kwargs: os._exit(23)
worker.run_once(sessionmaker(engine))
"""
    p = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=30)
    assert p.returncode == 23
    assert h.rows()["job"].payload["state"] == "running"
    assert start(browser_db) is None
    assert recover(browser_db, now=datetime.now(UTC) + timedelta(seconds=61)) == 1
    assert h.rows()["application"].status == "needs_verification"
    assert h.rows()["reservations"][0].status == "uncertain"


def test_result_event_replay_does_not_transition_or_spend_again(browser_db):
    h = Harness(browser_db)
    h.queue(gate="captcha")
    run_once(browser_db)
    rows = h.rows()
    token = rows["job"].payload["worker_token"]
    version = rows["application"].version
    result = {"kind": "manual_required", "reason": "captcha_manual_required"}
    with browser_db() as s:
        count = s.scalar(select(func.count()).select_from(ApplicationHistory))
    assert finish(browser_db, h.job_id, token, result)["kind"] == "manual_required"
    assert h.rows()["application"].version == version
    with browser_db() as s:
        assert s.scalar(select(func.count()).select_from(ApplicationHistory)) == count
    assert len(h.rows()["reservations"]) == 1
    with pytest.raises(ApplicationError, match="replay_conflict"):
        finish(browser_db, h.job_id, token, {"kind": "uncertain"})


def test_unknown_result_cannot_be_reported_as_real_submission(browser_db):
    h = Harness(browser_db)
    h.queue()
    w = start(browser_db)
    with pytest.raises(ApplicationError, match="invalid_browser_result"):
        finish(browser_db, h.job_id, w["token"], {"kind": "submitted", "evidence": "real"})
    assert h.rows()["attempts"][0].evidence is None


@pytest.mark.parametrize(
    "database", ["careerpilot", "careerpilot_integration_sandbox", "careerpilot_outreach_pilot"]
)
def test_production_and_existing_integration_database_targets_rejected(database):
    # URL validation rejects before a connection is requested; no production credentials.
    engine = create_engine(f"postgresql+psycopg://unused:unused@localhost/{database}")
    try:
        with sessionmaker(engine)() as s, pytest.raises(ApplicationError, match="isolated_browser"):
            isolated(s)
    finally:
        engine.dispose()


def test_migration_rejects_deployed_target_before_connection(monkeypatch):
    monkeypatch.setenv(
        "BROWSER_TEST_DATABASE_URL", "postgresql+psycopg://unused:unused@localhost/careerpilot"
    )
    with pytest.raises(ValueError, match="isolated_browser"):
        migrate.upgrade(Config("browser_alembic.ini"), "head")


def test_lost_capacity_binding_prevents_any_dispatch(browser_db):
    h = Harness(browser_db)
    h.queue()
    with browser_db.begin() as s:
        held = s.scalar(select(BudgetReservation).where(BudgetReservation.kind == "submission"))
        held.status = "released"
    with pytest.raises(ApplicationError, match="browser_reservation_not_held"):
        start(browser_db)
    assert h.rows()["job"].attempts == 0


def test_uncertain_requires_manual_evidence_not_automatic_retry(browser_db):
    h = Harness(browser_db)
    h.queue()
    w = start(browser_db)
    finish(browser_db, h.job_id, w["token"], {"kind": "uncertain"})
    rows = h.rows()
    app, attempt = rows["application"], rows["attempts"][0]
    with pytest.raises(ApplicationError, match="dedicated_command_required"):
        with browser_db.begin() as s:
            execute(
                s,
                app.id,
                Command(
                    event_id="auto-retry",
                    expected_version=app.version,
                    actor="careerpilot",
                    action="transition",
                    target="evaluating",
                ),
            )
    evidence = {
        "application_id": app.id,
        "attempt_id": attempt.id,
        "kind": "verified_not_submitted",
        "reference": "sandbox://evidence/manual-preview-review",
        "receipt_id": "synthetic-review",
        "artifact_sha256": "a" * 64,
        "captured_at": datetime.now(UTC),
        "verified": True,
        "simulated": True,
    }
    with browser_db.begin() as s:
        resolved = execute(
            s,
            app.id,
            Command(
                event_id="manual-resolve",
                expected_version=app.version,
                actor="manual",
                action="resolve",
                attempt_id=attempt.id,
                outcome="failed",
                evidence=evidence,
            ),
        )
    assert resolved["status"] == "failed"
    rows = h.rows()
    assert rows["reservations"][0].status == "failed"
    assert rows["attempts"][0].evidence["simulated"] is True
    assert start(browser_db) is None  # Manual resolution does not requeue the old job.


def test_worker_deadline_before_lease_expiry_and_late_ack(browser_db):
    h = Harness(browser_db)
    h.queue()
    w = start(browser_db)
    with browser_db.begin() as s:
        row = s.get(QueueOutbox, h.job_id)
        row.payload = {
            **row.payload,
            "deadline": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
        }
    with pytest.raises(ApplicationError, match="browser_execution_timeout"):
        with effect_guard(browser_db, h.job_id, w["token"]):
            pytest.fail("expired execution performed an effect")
    assert recover(browser_db) == 1
    with pytest.raises(ApplicationError, match="browser_worker_fenced"):
        finish(
            browser_db,
            h.job_id,
            w["token"],
            {"kind": "manual_required", "reason": "captcha_manual_required"},
        )
    assert h.rows()["reservations"][0].status == "uncertain"


def test_reusing_job_identity_with_changed_payload_is_rejected(browser_db):
    h = Harness(browser_db)
    h.queue()
    with pytest.raises(ApplicationError, match="idempotency_key_reused"):
        h.queue(gate="captcha")
    assert len(h.rows()["attempts"]) == len(h.rows()["reservations"]) == 1


def test_result_transaction_rollback_retains_dispatch_and_reservation(browser_db, monkeypatch):
    import app.browser.worker as worker

    h = Harness(browser_db)
    h.queue(gate="captcha")
    real_execute = worker.execute

    def aborted(*args, **kw):
        real_execute(*args, **kw)
        raise RuntimeError("abort_local_result_transaction")

    monkeypatch.setattr(worker, "execute", aborted)
    with pytest.raises(RuntimeError, match="abort_local_result"):
        run_once(browser_db)
    rows = h.rows()
    assert rows["application"].status == "processing"
    assert rows["reservations"][0].status == "pending"
    assert rows["job"].payload["state"] == "running" and not rows["job"].delivered
    with browser_db() as s:
        assert s.get(ApplicationHistory, h.job_id + ":result") is None
        assert s.get(QueueOutbox, h.job_id + ":result") is None
    monkeypatch.setattr(worker, "execute", real_execute)
    assert recover(browser_db, now=h.now + timedelta(minutes=16)) == 1
    assert h.rows()["reservations"][0].status == "uncertain"
