"""Controlled synthetic form POSTs, durable receipts, watchdog and reconciliation."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.applications.domain import ApplicationError, digest
from app.browser.control import control, set_stop
from app.browser.mock_portal import MockPortal
from app.browser.mock_store import MockReceipt
from app.browser.submission import publish, reconcile
from app.browser.supervised import run_owned
from app.browser.worker import recover, run_once
from app.models import QueueInbox
from sqlalchemy import func, select, text
from test_browser_worker import Harness, browser_db, db  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.browser]


@pytest.fixture
def mock_db(browser_db):  # noqa: F811
    with browser_db.begin() as s:
        s.execute(text("TRUNCATE browser_local.mock_receipts"))
    return browser_db


def approval(h):
    return {
        "action": "local_mock_submit",
        "application_id": h.state["application_id"],
        "package_hash": h.state["package_hash"],
        "preview_hash": h.preview["preview_sha256"],
        "portal": h.portal,
        "max_submissions": 1,
        "simulated": True,
        "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    }


def queued(sessions, portal="greenhouse", **kwargs):
    h = Harness(sessions, portal)
    h.queue(mock_approval=approval(h), **kwargs)
    return h


def receipts(sessions):
    with sessions() as s:
        return s.scalars(select(MockReceipt)).all()


@pytest.mark.parametrize("portal", ["greenhouse", "lever", "ashby"])
def test_confirmed_form_post_receipt_budget_and_idempotent_publication(mock_db, portal):
    h = queued(mock_db, portal)
    result = run_once(mock_db)
    assert result["kind"] == "confirmed", result
    assert result["simulated"] and result["application_status"] == "submitted"
    e = result["evidence"]
    assert (
        e["package_hash"] == h.state["package_hash"]
        and e["preview_hash"] == h.preview["preview_sha256"]
    )
    assert e["attempt_id"] == h.rows()["attempts"][0].id
    assert e["receipt_id"].startswith("mock-") and "SYNTHETIC" in e["confirmation_text"]
    assert e["artifact_sha256"] == digest({k: v for k, v in e.items() if k != "artifact_sha256"})
    assert h.rows()["reservations"][0].status == "confirmed"
    assert h.rows()["attempts"][0].evidence["simulated"] is True
    assert len(receipts(mock_db)) == 1
    assert run_once(mock_db) is None
    assert publish(mock_db) == 1 and publish(mock_db) == 0
    assert len(receipts(mock_db)) == len(h.rows()["attempts"]) == 1


@pytest.mark.parametrize("outcome", ["rejected", "validation_failure"])
def test_explicit_mock_rejection_is_not_uncertainty(mock_db, monkeypatch, outcome):
    import app.browser.mock_portal as portal

    original = portal.record_response
    monkeypatch.setattr(
        portal, "record_response", lambda s, b, f, e, o: original(s, b, f, e, outcome)
    )
    h = queued(mock_db)
    result = run_once(mock_db)
    assert result["kind"] == outcome and result["application_status"] == "failed"
    assert h.rows()["reservations"][0].status == "failed"
    assert len(receipts(mock_db)) == 1


@pytest.mark.parametrize(
    "bad", ["package_hash", "preview_hash", "application_id", "portal", "expiry", "real", "limit"]
)
def test_exact_mock_approval_required(mock_db, bad):
    h = Harness(mock_db)
    a = approval(h)
    if bad in {"package_hash", "preview_hash"}:
        a[bad] = "0" * 64
    elif bad == "application_id":
        a[bad] = "another-application"
    elif bad == "portal":
        a[bad] = "lever"
    elif bad == "expiry":
        a["expires_at"] = (h.now - timedelta(seconds=1)).isoformat()
    elif bad == "real":
        a["simulated"] = False
    else:
        a["max_submissions"] = 2
    with pytest.raises((ApplicationError, ValueError)):
        h.queue(mock_approval=a)
    assert not h.rows()["attempts"] and not receipts(mock_db)


@pytest.mark.parametrize(
    "case", ["changed_value", "empty_required", "changed_upload", "external_action"]
)
def test_final_preview_validation_prevents_click(mock_db, monkeypatch, case):
    original = MockPortal.final_validation

    def changed(self):
        if case == "changed_value":
            self.page.locator("#name").fill("Unapproved value")
        elif case == "empty_required":
            self.page.locator("#name").fill("")
        elif case == "changed_upload":
            self.page.locator("#resume").set_input_files(
                {"name": "bad.pdf", "mimeType": "application/pdf", "buffer": b"bad"}
            )
        else:
            self.page.locator("form").evaluate("e=>e.action='https://employer.invalid/submit'")
        return original(self)

    monkeypatch.setattr(MockPortal, "final_validation", changed)
    h = queued(mock_db)
    result = run_once(mock_db)
    assert result["kind"] in {"validation_failure", "manual_required"}
    assert not receipts(mock_db) and h.rows()["application"].submitted_at is None
    assert not h.rows()["job"].payload.get("submission_started_at")


@pytest.mark.parametrize(
    "gate", ["captcha", "otp", "authentication", "assessment", "unsupported", "questions"]
)
def test_manual_intervention_before_submission(mock_db, gate):
    h = queued(mock_db, gate="none" if gate == "questions" else gate, manual=gate == "questions")
    result = run_once(mock_db)
    assert result["kind"] == "manual_required" and not result["submission_intent_recorded"]
    assert not receipts(mock_db) and h.rows()["application"].status == "blocked"


def test_preview_only_jobs_still_cannot_submit(mock_db):
    h = Harness(mock_db)
    h.queue()
    assert run_once(mock_db)["kind"] == "preview_complete"
    assert not receipts(mock_db)


def test_before_submission_failure_is_not_attempted(mock_db, monkeypatch):
    def fail(*a, **k):
        raise TimeoutError()

    monkeypatch.setattr(MockPortal, "fill_preview", fail)
    h = queued(mock_db)
    assert run_once(mock_db)["kind"] == "not_attempted"
    assert not receipts(mock_db) and h.rows()["reservations"][0].status == "failed"


@pytest.mark.parametrize(
    "point", ["during", "accepted_before_confirmation", "confirmed_before_commit", "browser_closed"]
)
def test_uncertain_windows_require_reconciliation_without_retry(mock_db, monkeypatch, point):
    import app.browser.mock_portal as portal
    import app.browser.submission as submission

    h = queued(mock_db)
    original = portal.record_response
    if point in {"during", "accepted_before_confirmation"}:

        def lost(s, b, f, e, o):
            if point == "accepted_before_confirmation":
                original(s, b, f, e, o)
            raise ConnectionError("untrusted body must not be logged")

        monkeypatch.setattr(portal, "record_response", lost)
        result = run_once(mock_db)
        assert result["kind"] == "uncertain"
    elif point == "browser_closed":

        def close(self):
            self.browser.close()
            raise RuntimeError("browser_disconnected")

        monkeypatch.setattr(MockPortal, "click_once", close)
        assert run_once(mock_db)["kind"] == "uncertain"
    else:
        original_execute = submission.execute

        def abort(*args, **kwargs):
            original_execute(*args, **kwargs)
            raise RuntimeError("commit_failure")

        monkeypatch.setattr(submission, "execute", abort)
        with pytest.raises(RuntimeError):
            run_once(mock_db)
        monkeypatch.setattr(submission, "execute", original_execute)
        assert recover(mock_db, now=datetime.now(UTC) + timedelta(seconds=61)) == 1
    assert h.rows()["reservations"][0].status == "uncertain"
    assert h.rows()["application"].status == "needs_verification"
    assert run_once(mock_db) is None
    assert "untrusted body" not in str(h.rows()["job"].payload)
    version = h.rows()["application"].version
    if point in {"accepted_before_confirmation", "confirmed_before_commit"}:
        assert len(receipts(mock_db)) == 1
        with pytest.raises(ApplicationError, match="manual_reconciliation"):
            reconcile(mock_db, h.job_id, actor="careerpilot", expected_version=version)
        r = reconcile(mock_db, h.job_id, actor="manual", expected_version=version)
        assert r["kind"] == "confirmed" and r["simulated"]
        assert reconcile(mock_db, h.job_id, actor="manual", expected_version=version) == r
        assert h.rows()["reservations"][0].status == "confirmed"
        assert len(receipts(mock_db)) == 1 and run_once(mock_db) is None
    else:
        with pytest.raises(ApplicationError, match="mock_receipt_required"):
            reconcile(mock_db, h.job_id, actor="manual", expected_version=version)
        assert h.rows()["reservations"][0].status == "uncertain"


def test_stop_after_intent_before_click_prevents_post(mock_db, monkeypatch):
    import app.browser.submission as submission

    original = submission.begin_dispatch

    def stop(s, w):
        original(s, w)
        with s.begin() as session:
            set_stop(session, True, control(session).generation, reason="operator_stop")

    monkeypatch.setattr(submission, "begin_dispatch", stop)
    h = queued(mock_db)
    assert run_once(mock_db)["kind"] == "uncertain"
    assert not receipts(mock_db) and h.rows()["reservations"][0].status == "uncertain"


def test_stop_after_acceptance_does_not_erase_accepted_evidence(mock_db, monkeypatch):
    import app.browser.submission as submission

    original = submission.complete

    def stop(s, w, *a, **k):
        with s.begin() as session:
            set_stop(session, True, control(session).generation, reason="operator_stop")
        return original(s, w, *a, **k)

    monkeypatch.setattr(submission, "complete", stop)
    h = queued(mock_db)
    assert run_once(mock_db)["kind"] == "confirmed"
    assert h.rows()["reservations"][0].status == "confirmed"


def test_concurrent_workers_make_one_post(mock_db, monkeypatch):
    h = queued(mock_db)
    import app.browser.mock_portal as portal

    calls = []
    original = portal.record_response

    def observed(*a, **k):
        calls.append(1)
        return original(*a, **k)

    monkeypatch.setattr(portal, "record_response", observed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run_once(mock_db), range(2)))
    assert sum(r is not None for r in results) == 1 and len(calls) == 1
    assert len(receipts(mock_db)) == len(h.rows()["attempts"]) == 1


@pytest.mark.parametrize(
    "field", ["attempt_id", "package_hash", "confirmation_text", "artifact_sha256", "simulated"]
)
def test_forged_receipt_does_not_confirm_submission(mock_db, monkeypatch, field):
    original = MockPortal.click_once

    def tampered(self):
        evidence = deepcopy(original(self))
        evidence[field] = False if field == "simulated" else "tampered"
        return evidence

    monkeypatch.setattr(MockPortal, "click_once", tampered)
    h = queued(mock_db)
    with pytest.raises(ApplicationError):
        run_once(mock_db)
    assert h.rows()["application"].status == "processing"  # acknowledgment failed atomically
    assert recover(mock_db, now=datetime.now(UTC) + timedelta(seconds=61)) == 1
    assert h.rows()["reservations"][0].status == "uncertain"


def test_outbox_lost_ack_replays_only_publication(mock_db, monkeypatch):
    import app.browser.submission as submission

    h = queued(mock_db)
    run_once(mock_db)
    version = h.rows()["application"].version
    original = submission.accept_publication

    def lost(*a):
        original(*a)
        raise ConnectionError()

    monkeypatch.setattr(submission, "accept_publication", lost)
    assert publish(mock_db) == 0
    monkeypatch.setattr(submission, "accept_publication", original)
    assert publish(mock_db) == 1 and publish(mock_db) == 0
    assert len(receipts(mock_db)) == 1 and h.rows()["application"].version == version
    with mock_db() as s:
        assert s.scalar(select(func.count()).select_from(QueueInbox)) == 1


@pytest.mark.parametrize("fault", ["none", "hang", "exit_after_accept"])
def test_owned_windows_watchdog_and_actual_worker_death(mock_db, fault):
    h = queued(mock_db)
    unrelated = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        report = run_owned(
            mock_db, h.job_id, timeout=10 if fault == "hang" else 30, test_fault=fault
        )
        assert report["browser_started"]
        assert report["owned_processes_total"] >= 3 and report["owned_processes_active"] == 0
        assert unrelated.poll() is None
        assert report["timed_out"] == (fault == "hang")
        if fault == "none":
            assert h.rows()["application"].status == "submitted"
        else:
            assert h.rows()["reservations"][0].status == "uncertain"
            assert run_once(mock_db) is None
            if fault == "exit_after_accept":
                assert len(receipts(mock_db)) == 1
                reconcile(
                    mock_db,
                    h.job_id,
                    actor="manual",
                    expected_version=h.rows()["application"].version,
                )
                assert h.rows()["application"].status == "submitted"
    finally:
        # Only this test-owned sleeper is stopped, via its retained Popen handle.
        unrelated.kill()
        unrelated.wait(timeout=5)


def test_preview_runner_cannot_consume_submission_job(mock_db):
    h = queued(mock_db)
    assert run_once(mock_db, mock_allowed=False) is None
    assert h.rows()["job"].payload["state"] == "queued"
    assert not receipts(mock_db)


def test_receipt_recomputed_hash_still_requires_provider_record(mock_db, monkeypatch):
    original = MockPortal.click_once

    def forged(self):
        e = deepcopy(original(self))
        e["confirmation_text"] = "Forged confirmation"
        e["artifact_sha256"] = digest({k: v for k, v in e.items() if k != "artifact_sha256"})
        return e

    monkeypatch.setattr(MockPortal, "click_once", forged)
    h = queued(mock_db)
    with pytest.raises(ApplicationError, match="not_in_provider_ledger"):
        run_once(mock_db)
    assert h.rows()["application"].status == "processing"


@pytest.mark.parametrize("change", ["lease", "package", "reservation"])
def test_final_guard_checks_current_claim_before_submission(mock_db, monkeypatch, change):
    from app.models import Application, ApplicationAttempt, BudgetReservation

    original = MockPortal.fill_preview
    h = queued(mock_db)

    def stale(self, *a, **k):
        result = original(self, *a, **k)
        with mock_db.begin() as s:
            if change == "lease":
                row = s.scalar(select(ApplicationAttempt))
                row.lease_until = datetime.now(UTC) - timedelta(seconds=1)
            elif change == "package":
                app = s.get(Application, h.state["application_id"])
                app.package = {**app.package, "package_hash": "0" * 64}
            else:
                held = s.scalar(
                    select(BudgetReservation).where(BudgetReservation.kind == "submission")
                )
                held.status = "uncertain"
        return result

    monkeypatch.setattr(MockPortal, "fill_preview", stale)
    if change == "reservation":
        with pytest.raises(ApplicationError):
            run_once(mock_db)
    else:
        r = run_once(mock_db)
        assert r["kind"] in {"not_attempted", "uncertain"}
    assert not receipts(mock_db)
    assert not h.rows()["job"].payload.get("submission_started_at")


def test_mock_browser_blocks_external_and_other_loopback_navigation(mock_db):
    from app.browser.fixtures import ORIGIN
    from app.browser.submission import binding
    from app.browser.worker import start
    from playwright.sync_api import Error

    h = queued(mock_db)
    work = start(mock_db)
    with MockPortal(mock_db, work, binding(work, h.rows()["attempts"][0].id)) as b:
        for url in [
            "https://employer.invalid/apply",
            "http://127.0.0.1:5678/",
            ORIGIN + "/unapproved",
        ]:
            with pytest.raises(Error):
                b.page.goto(url)
        assert b.blocked_requests == 3 and b.post_count == 0
    assert not receipts(mock_db)


def test_watchdog_assignment_failure_never_launches_browser(mock_db, monkeypatch):
    from app.browser.supervised import OwnedJob

    h = queued(mock_db)

    def deny(*a):
        raise RuntimeError("assignment_denied")

    monkeypatch.setattr(OwnedJob, "assign", deny)
    with pytest.raises(RuntimeError, match="assignment_denied"):
        run_owned(mock_db, h.job_id, timeout=10)
    assert h.rows()["job"].payload["state"] == "queued" and not receipts(mock_db)
