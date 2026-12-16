# ruff: noqa: F811
"""Same dormant runtime bridge, actual local Chromium and canonical PostgreSQL tables."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from app.applications.assisted import prepare
from app.applications.budgets import Limits, configure
from app.applications.domain import ApplicationError, digest
from app.browser.campaign import run
from app.browser.fixtures import resume_bytes
from app.campaigns import execution
from app.campaigns.store import activate_local, revoke
from app.models import Application, ApplicationAttempt, BudgetReservation, QueueOutbox
from sqlalchemy import select
from test_browser_worker import browser_db, db  # noqa: F401
from test_campaign_authorization import objects

pytestmark = [pytest.mark.integration, pytest.mark.browser]

DOCUMENT = """<!doctype html><form onsubmit="event.preventDefault();this.outerHTML=
  '<h1 id=confirmation>Application received — SYNTHETIC ONLY</h1><p id=receipt>SYNTHETIC-42</p>'">
  <label for=n>Full name</label><input id=n required>
  <label for=e>Email address</label><input id=e type=email required>
  <label for=r>Resume (PDF, 5 MB)</label><input id=r type=file accept='.pdf' required>
  <button type=submit>Submit application</button></form>"""
ADAPTER = {
    "id": "standard_html",
    "confirmation_selector": "#confirmation",
    "receipt_selector": "#receipt",
}


def setup(sessions):
    now = datetime.now(UTC)
    manifest, scope = objects(now)
    scope.answers = {"name": "Synthetic Student", "email": "student@example.invalid"}
    scope.resume_sha256 = hashlib.sha256(resume_bytes("sde")).hexdigest()
    manifest.resume_hashes = {"sde": scope.resume_sha256}
    manifest.answer_hashes = {k: digest(v) for k, v in scope.answers.items()}
    manifest.adapter_hashes = {ADAPTER["id"]: digest(ADAPTER)}
    p = {
        "kind": "synthetic_demo",
        "url": scope.url,
        "track": "summer",
        "job_key": "synthetic-runtime",
        "company": "Synthetic Employer",
        "title": scope.role,
        "resume": {"family": "sde", "sha256": scope.resume_sha256},
        "blockers": [],
        "answers": [
            {"key": k, "text": v, "requires_confirmation": False} for k, v in scope.answers.items()
        ],
    }
    p["package_hash"] = digest(p)
    scope.package_sha256 = p["package_hash"]
    budget = "sandbox-runtime-campaign"
    with sessions.begin() as s:
        configure(s, budget, Limits())
        activate_local(s, budget, manifest, manifest.fingerprint())
        app = prepare(s, p, "prepare-synthetic-runtime", candidate_ref=scope.candidate_ref)
    return budget, manifest, scope, app["application_id"]


def asset_loader(_):
    return {"name": "Synthetic.pdf", "mimeType": "application/pdf", "buffer": resume_bytes("sde")}


def test_real_transport_code_with_in_memory_portal_and_durable_result(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    result = run(
        browser_db, key, asset_loader=asset_loader, adapter=ADAPTER, local_document=DOCUMENT
    )
    assert result["kind"] == "confirmed", result
    assert result["simulated"] and not result["automatic_retry"]
    assert (
        run(browser_db, key, asset_loader=asset_loader, adapter=ADAPTER, local_document=DOCUMENT)
        is None
    )
    with browser_db() as s:
        app = s.get(Application, app_id)
        assert app.status == "submitted" and app.mode == "assisted"
        assert s.scalar(select(BudgetReservation)).status == "confirmed"
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1
        assert (
            s.scalar(select(QueueOutbox).where(QueueOutbox.id == key + ":result")).delivered
            is False
        )


@pytest.mark.parametrize(
    "change,expected",
    [
        ("captcha", "manual_required"),
        ("declaration", "manual_required"),
        ("missing_receipt", "uncertain"),
        ("wrong_asset", "manual_required"),
        ("existing_receipt", "manual_required"),
        ("external_navigation", "uncertain"),
    ],
)
def test_portal_failures_do_not_become_success_or_retry(browser_db, change, expected):
    budget, _, scope, app_id = setup(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    doc = DOCUMENT
    loader = asset_loader
    if change == "captcha":
        doc = '<div class="g-recaptcha">Challenge</div>' + doc
    elif change == "declaration":
        doc = doc.replace(
            "<button type=submit>",
            "<label for=c>I certify citizenship</label>"
            "<input id=c type=checkbox required><button type=submit>",
        )
    elif change == "missing_receipt":
        doc = doc.replace("id=receipt", "id=unrecognized")
    elif change == "existing_receipt":
        doc = "<p id=receipt>Old receipt</p>" + doc
    elif change == "external_navigation":
        doc = doc.replace(
            "event.preventDefault();",
            "event.preventDefault();location.href='https://blocked.invalid';",
        )
    elif change == "wrong_asset":

        def loader(_):
            return {"name": "Synthetic.pdf", "buffer": b"%PDF-changed"}

    result = run(browser_db, key, asset_loader=loader, adapter=ADAPTER, local_document=doc)
    assert result["kind"] == expected
    assert execution.start(browser_db, key) is None
    with browser_db() as s:
        reservation = s.scalar(select(BudgetReservation))
        assert reservation.status == ("uncertain" if expected == "uncertain" else "failed")


def test_concurrency_and_crash_after_dispatch_preserve_capacity(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    with ThreadPoolExecutor(max_workers=2) as pool:
        keys = list(
            pool.map(lambda _: execution.admit(browser_db, app_id, budget, scope), range(2))
        )
    assert keys[0] == keys[1]
    with ThreadPoolExecutor(max_workers=2) as pool:
        tokens = list(pool.map(lambda _: execution.start(browser_db, keys[0]), range(2)))
    assert sum(t is not None for t in tokens) == 1
    token = next(t for t in tokens if t)
    preview = {"synthetic": True}
    preview["sha256"] = digest(preview)
    execution.intent(browser_db, keys[0], token, preview)
    assert execution.recover(browser_db, now=datetime.now(UTC) + timedelta(minutes=10)) == 1
    assert execution.start(browser_db, keys[0]) is None
    with browser_db() as s:
        assert s.scalar(select(BudgetReservation)).status == "uncertain"


def test_revocation_prevents_both_new_job_and_started_worker(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    token = execution.start(browser_db, key)
    with browser_db.begin() as s:
        revoke(s, budget, 1)
    with pytest.raises(ApplicationError, match="not_active"):
        with execution.Guard(browser_db, key, token)():
            pytest.fail("must not execute")


@pytest.mark.parametrize(
    "outcome,held_status", [("submitted", "confirmed"), ("not_submitted", "released")]
)
def test_uncertain_human_reconciliation_reuses_reservation_and_never_retries(
    browser_db, outcome, held_status
):
    from app.applications.assisted import record as human_record

    budget, _, scope, app_id = setup(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    token = execution.start(browser_db, key)
    with browser_db.begin() as s:
        app = s.get(Application, app_id)
        with pytest.raises(ApplicationError, match="uncertain_attempt_required"):
            human_record(
                s,
                app_id,
                app.version,
                "early",
                "submitted",
                "https://example.invalid/receipt",
                "Synthetic receipt",
                receipt_confirmed=True,
            )
    execution.finish(browser_db, key, token, "uncertain")
    with browser_db.begin() as s:
        version = s.get(Application, app_id).version
        result = human_record(
            s,
            app_id,
            version,
            "manual-resolution",
            outcome,
            "https://example.invalid/receipt",
            "Synthetic employer evidence reviewed",
            receipt_confirmed=True,
        )
        assert not result["automatic_retry"] and not result["provider_verified"]
    with browser_db.begin() as s:
        human_record(
            s,
            app_id,
            version,
            "manual-resolution",
            outcome,
            "https://example.invalid/receipt",
            "Synthetic employer evidence reviewed",
            receipt_confirmed=True,
        )
        reservations = s.scalars(select(BudgetReservation)).all()
        assert len(reservations) == 1 and reservations[0].status == held_status
        assert s.get(QueueOutbox, key).payload["state"] == "uncertain"
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1
    assert execution.start(browser_db, key) is None
    assert execution.publish_results(browser_db) == 2
    assert execution.publish_results(browser_db) == 0


def test_two_step_native_navigation_and_required_validation(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    second = """<input id=n type=hidden value='Synthetic Student'>
      <label for=e>Email address</label><input id=e type=email required>
      <label for=r>Resume</label><input id=r type=file accept=.pdf required>
      <button type=submit>Submit application</button>"""
    doc = DOCUMENT.replace("<label for=e>Email address</label><input id=e type=email required>", "")
    start = doc.index("<label for=r>")
    doc = (
        doc[:start] + '<button type=button onclick="this.form.innerHTML='
        "document.querySelector('#next').innerHTML\">Next</button></form>"
    )
    doc += "<template id=next>" + second + "</template>"
    key = execution.admit(browser_db, app_id, budget, scope)
    result = run(browser_db, key, asset_loader=asset_loader, adapter=ADAPTER, local_document=doc)
    assert result["kind"] == "confirmed", result


def test_local_campaign_cannot_open_real_network(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    result = run(browser_db, key, asset_loader=asset_loader, adapter=ADAPTER)
    assert result["kind"] == "not_attempted"
