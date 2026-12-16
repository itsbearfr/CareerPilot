"""Actual Playwright + PostgreSQL, synthetic Ethereal reconstruction only."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.applications.domain import ApplicationError, digest
from app.browser.control import control, set_stop
from app.browser.independent import CONSENT, URL, AttendedPortal, set_baseline
from app.browser.local import BrowserBlocked
from app.browser.mock_store import MockReceipt
from app.browser.submission import publish, reconcile
from app.browser.worker import recover, run_once, start
from app.dashboard.independent import Approval, approve_case, prepare_case, preview_case, readiness
from app.models import Application, BudgetReservation, QueueOutbox
from sqlalchemy import select, text
from test_browser_worker import browser_db, db  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.browser]


@pytest.fixture
def store(browser_db):  # noqa: F811
    with browser_db.begin() as s:
        s.execute(text("TRUNCATE browser_local.mock_receipts"))
        set_baseline(s, outstanding=0, contained=True, evidence="a" * 64, simulated=True)
    return browser_db


def review(store):
    state = prepare_case(store, uuid4().hex)
    assert state["status"] == "prepared", state
    preview = preview_case(store, state["application_id"])
    body = Approval.model_validate(
        {
            "expected_version": state["version"],
            "attended": {
                "action": "attended_local_submission",
                "owner": "careerpilot",
                "application_id": state["application_id"],
                "package_hash": state["package_hash"],
                "preview_hash": preview["preview_sha256"],
                "consent_sha256": digest(CONSENT),
                "consent_accepted": True,
                "human_attended": True,
                "simulated": True,
                "max_submissions": 1,
                "expires_at": datetime.now(UTC) + timedelta(minutes=5),
            },
        }
    )
    return state, preview, body


def test_complete_independent_roundtrip(store):
    state, preview, body = review(store)
    queued = approve_case(store, state["application_id"], body)
    result = run_once(store, queued["job_id"])
    assert result["kind"] == "confirmed", result
    assert result["final_preview"]["consent_accepted"]
    assert result["final_preview"]["sha256"] == digest(
        {k: v for k, v in result["final_preview"].items() if k != "sha256"}
    )
    assert result["simulated"] and result["evidence_class"] == "synthetic_mock_submission"
    with store() as s:
        app = s.get(Application, state["application_id"])
        assert app.status == "submitted" and app.owner == "careerpilot"
        assert len(s.scalars(select(MockReceipt)).all()) == 1
        holds = s.scalars(
            select(BudgetReservation).where(BudgetReservation.kind == "submission")
        ).all()
        assert len(holds) == 1 and holds[0].status == "confirmed"
    assert approve_case(store, state["application_id"], body)["replayed"]
    assert run_once(store, queued["job_id"]) is None
    assert publish(store) >= 1
    assert publish(store) == 0
    assert readiness(store)["real_execution_enabled"] is False


@pytest.mark.parametrize("unknown,contained", [(None, True), (0, False), (30, True)])
def test_unknown_or_exhausted_capacity_and_containment_block_before_reservation(
    store, unknown, contained
):
    state, _, body = review(store)
    with store.begin() as s:
        set_baseline(s, outstanding=unknown, contained=contained, evidence="b" * 64, simulated=True)
    with pytest.raises((ApplicationError, BrowserBlocked)):
        approve_case(store, state["application_id"], body)
    with store() as s:
        assert s.get(Application, state["application_id"]).status == "prepared"
        assert not s.scalars(
            select(BudgetReservation).where(BudgetReservation.kind == "submission")
        ).all()


@pytest.mark.parametrize(
    "field,value",
    [
        ("owner", "bear"),
        ("simulated", False),
        ("human_attended", False),
        ("consent_accepted", False),
        ("max_submissions", 2),
    ],
)
def test_invalid_attended_authority_rejected(store, field, value):
    _, _, body = review(store)
    raw = body.model_dump()
    raw["attended"][field] = value
    with pytest.raises(ValueError):
        Approval.model_validate(raw)


@pytest.mark.parametrize("field", ["package_hash", "preview_hash", "consent_sha256", "expires_at"])
def test_approval_binding_or_expiry_rejected(store, field):
    state, _, body = review(store)
    raw = body.model_dump()
    raw["attended"][field] = (
        datetime.now(UTC) - timedelta(seconds=1) if field == "expires_at" else "0" * 64
    )
    with pytest.raises((ValueError, ApplicationError, BrowserBlocked)):
        approve_case(store, state["application_id"], Approval.model_validate(raw))


def test_concurrent_approval_dispatch_is_single(store):
    state, _, body = review(store)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(lambda _: approve_case(store, state["application_id"], body), range(3))
        )
    assert len({r["job_id"] for r in results}) == 1
    with ThreadPoolExecutor(max_workers=3) as pool:
        work = list(pool.map(lambda _: start(store, results[0]["job_id"]), range(3)))
    assert sum(x is not None for x in work) == 1


def test_stop_blocks_new_action(store):
    state, _, body = review(store)
    q = approve_case(store, state["application_id"], body)
    with store.begin() as s:
        c = control(s)
        set_stop(s, True, c.generation, reason="operator_stop")
    with pytest.raises(ApplicationError, match="browser_stopped"):
        run_once(store, q["job_id"])
    with store() as s:
        assert not s.scalars(select(MockReceipt)).all()


@pytest.mark.parametrize("gate", ["captcha", "otp", "authentication", "assessment", "unsupported"])
def test_manual_gate_is_detected_without_answering(gate):
    with AttendedPortal(gate=gate) as browser:
        with pytest.raises(BrowserBlocked):
            browser.schema()


@pytest.mark.parametrize(
    "url",
    [
        "https://etherealsoftech.com/careers/apply/",
        "http://localhost:47835/ethereal-local",
        URL + "?changed=1",
    ],
)
def test_external_or_changed_destination_fails_before_browser(url):
    with pytest.raises(BrowserBlocked, match="external_application_execution_disabled"):
        AttendedPortal(destination=url)


def test_lost_ack_retains_capacity_and_reconciles_without_resubmit(store, monkeypatch):
    original = AttendedPortal.click_once

    def lost(self):
        original(self)
        raise TimeoutError("synthetic lost response")

    monkeypatch.setattr(AttendedPortal, "click_once", lost)
    state, _, body = review(store)
    q = approve_case(store, state["application_id"], body)
    result = run_once(store, q["job_id"])
    assert result["kind"] == "uncertain"
    with store() as s:
        app = s.get(Application, state["application_id"])
        version = app.version
        assert app.status == "needs_verification"
        assert len(s.scalars(select(MockReceipt)).all()) == 1
        assert (
            s.scalar(select(BudgetReservation).where(BudgetReservation.kind == "submission")).status
            == "uncertain"
        )
    assert run_once(store, q["job_id"]) is None
    result = reconcile(store, q["job_id"], actor="manual", expected_version=version)
    assert result["application_status"] == "submitted"


def test_final_preview_change_prevents_dispatch(store, monkeypatch):
    original = AttendedPortal.final_validation

    def tamper(self):
        self.page.locator("#role").select_option("")
        return original(self)

    monkeypatch.setattr(AttendedPortal, "final_validation", tamper)
    state, _, body = review(store)
    q = approve_case(store, state["application_id"], body)
    result = run_once(store, q["job_id"])
    assert result["kind"] == "validation_failure"
    with store() as s:
        assert not s.scalars(select(MockReceipt)).all()


def test_worker_interruption_never_requeues(store):
    state, _, body = review(store)
    q = approve_case(store, state["application_id"], body)
    assert start(store, q["job_id"])
    recover(store, now=datetime.now(UTC) + timedelta(hours=1))
    with store() as s:
        assert s.get(Application, state["application_id"]).status == "needs_verification"
        assert s.get(QueueOutbox, q["job_id"]).payload["state"] == "uncertain"
    assert run_once(store, q["job_id"]) is None


def test_external_browser_requests_are_aborted():
    with AttendedPortal() as browser:
        result = browser.page.evaluate(
            "async()=>{try{await fetch('https://employer.invalid/submit',"
            "{method:'POST',body:'synthetic'});return false}catch{return true}}"
        )
        assert result and browser.post_count == 0


def test_careerpilot_owner_cannot_be_replaced_by_bear(store):
    from app.applications.service import Command, execute

    state, _, body = review(store)
    with store.begin() as s:
        current = execute(
            s,
            state["application_id"],
            Command(
                event_id="new-owner",
                expected_version=state["version"],
                actor="manual",
                action="assign",
                owner="bear",
            ),
        )
    body.expected_version = current["version"]
    with pytest.raises(ApplicationError, match="owner_mismatch"):
        approve_case(store, state["application_id"], body)


def test_stop_between_preview_and_filling_prevents_submission(store, monkeypatch):
    original = AttendedPortal.fill_preview

    def stopped(self, *args, **kw):
        with store.begin() as s:
            c = control(s)
            set_stop(s, True, c.generation, reason="operator_stop")
        return original(self, *args, **kw)

    monkeypatch.setattr(AttendedPortal, "fill_preview", stopped)
    state, _, body = review(store)
    q = approve_case(store, state["application_id"], body)
    result = run_once(store, q["job_id"])
    assert result["kind"] == "not_attempted"
    with store() as s:
        assert not s.scalars(select(MockReceipt)).all()


def test_api_requires_auth_and_preserves_production_unknowns(store):
    from app.dashboard.api import create_dashboard
    from fastapi.testclient import TestClient

    token = "synthetic-independent-" + "x" * 40
    app = create_dashboard(store.kw["bind"], token)
    with TestClient(
        app, base_url="http://127.0.0.1:8011", headers={"Origin": "http://127.0.0.1:8011"}
    ) as c:
        assert c.get("/api/independent").status_code == 401
        assert c.post("/login", json={"token": token}).status_code == 200
        report = c.get("/api/product").json()["independent"]
        assert report["production_capacity"] is None and report["real_execution_enabled"] is False
        assert report["owner"] == "careerpilot"
        assert (
            c.post(
                "/api/independent/baseline",
                json={
                    "simulated": False,
                    "contained": True,
                    "outstanding": 0,
                    "evidence_sha256": "a" * 64,
                },
            ).status_code
            == 422
        )
        assert (
            c.post(
                "/api/independent/prepare",
                json={"operation_id": uuid4().hex, "url": "https://etherealsoftech.com"},
            ).status_code
            == 422
        )
        state = c.post("/api/independent/prepare", json={"operation_id": uuid4().hex}).json()
        preview = c.get("/api/independent/preview/" + state["application_id"]).json()
        assert preview["portal"] == "ethereal_local" and preview["submission_authorized"] is False
