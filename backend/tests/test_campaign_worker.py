# ruff: noqa: F811
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.applications.budgets import Limits, bind, configure
from app.applications.domain import ApplicationError, Owner, digest
from app.applications.fixtures import scenario
from app.applications.preparation import Package
from app.applications.service import Command, create_application, execute
from app.browser.control import control, set_stop
from app.browser.fixtures import resume_bytes
from app.browser.local import LocalBrowser, questions_for
from app.browser.worker import effect_guard, recover, run_once, start
from app.campaigns.runner import queue_application, route_batch
from app.campaigns.store import activate_local, current, revoke
from app.models import (
    Application,
    ApplicationAttempt,
    ApplicationHistory,
    BudgetReservation,
    CampaignBudget,
)
from sqlalchemy import select
from test_browser_worker import browser_db, db  # noqa: F401
from test_campaign_authorization import objects

pytestmark = [pytest.mark.integration, pytest.mark.browser]


def prepared(sessions, *, portal="greenhouse", budget=None):
    now = datetime.now(UTC)
    data, prep = scenario(now)
    key = uuid4().hex
    data.owner = Owner.CAREERPILOT
    data.job_key += key
    prep.job.job_ref = data.job_key
    data.application_url += "-" + key
    with LocalBrowser(portal) as browser:
        prep.questions = questions_for(browser.schema())
    for resume in prep.resumes:
        resume.sha256 = hashlib.sha256(resume_bytes(resume.family)).hexdigest()
    with sessions.begin() as s:
        budget = budget or "sandbox-campaign-" + key
        if not s.get(CampaignBudget, budget):
            configure(s, budget, Limits())
            bind(s, data.campaign_ref, budget)
        state = create_application(s, data, "create-" + key, now)
        for action, kw in [
            ("transition", {"target": "evaluating"}),
            ("prepare", {"preparation": prep}),
        ]:
            state = execute(
                s,
                state["application_id"],
                Command(
                    event_id=action + key,
                    expected_version=state["version"],
                    actor="manual" if action == "transition" else "careerpilot",
                    action=action,
                    **kw,
                ),
                now,
            )
        app = s.get(Application, state["application_id"])
        package = Package.model_validate(app.package)
    with LocalBrowser(portal) as browser:
        preview = browser.package_preview(package)
    manifest, scope = objects(now)
    manifest.resume_hashes = {package.resume.family: package.resume.sha256}
    scope.resume_family, scope.resume_sha256 = package.resume.family, package.resume.sha256
    scope.answers = {a.key: a.text for a in package.answers}
    manifest.answer_hashes = {k: digest(v) for k, v in scope.answers.items()}
    scope.package_sha256, scope.url = package.package_hash, data.application_url
    return (
        budget,
        manifest,
        {"application_id": state["application_id"], "scope": scope, "preview": preview},
    )


@pytest.mark.parametrize("portal", ["greenhouse", "lever", "ashby"])
def test_campaign_authorizes_normal_browser_submission_and_replay(browser_db, portal):
    budget, manifest, item = prepared(browser_db, portal=portal)
    with browser_db.begin() as s:
        activate_local(s, budget, manifest, manifest.fingerprint())
    assert len(route_batch(browser_db, [item])["queued"]) == 1
    result = run_once(browser_db)
    assert result["kind"] == "confirmed", result
    assert result["simulated"] and result["application_status"] == "submitted"
    assert len(route_batch(browser_db, [item])["queued"]) == 1  # same durable job
    assert run_once(browser_db) is None
    with browser_db() as s:
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1
        events = s.scalars(select(ApplicationHistory)).all()
        assert not any(e.action == "approve" for e in events)
        assert any(e.action == "campaign_approval" and e.actor == "careerpilot" for e in events)
        assert [
            r.status
            for r in s.scalars(
                select(BudgetReservation).where(BudgetReservation.kind == "submission")
            )
        ] == ["confirmed"]


def test_unsupported_opportunity_does_not_stop_next_application(browser_db):
    budget, manifest, good = prepared(browser_db)
    _, _, bad = prepared(browser_db, budget=budget)
    bad["scope"].declarations = ["New personal declaration"]
    with browser_db.begin() as s:
        activate_local(s, budget, manifest, manifest.fingerprint())
    report = route_batch(browser_db, [bad, good])
    assert len(report["intervention"]) == len(report["queued"]) == 1
    assert run_once(browser_db)["kind"] == "confirmed"
    with browser_db() as s:
        assert s.get(Application, bad["application_id"]).next_action == "campaign_intervention"
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1


def test_revoked_authority_blocks_effect_and_recovery_does_not_retry(browser_db):
    budget, manifest, item = prepared(browser_db)
    with browser_db.begin() as s:
        event = activate_local(s, budget, manifest, manifest.fingerprint())
        queue_application(s, **item)
    work = start(browser_db)
    with browser_db.begin() as s:
        revoke(s, budget, event["generation"])
    with pytest.raises(ApplicationError, match="campaign_not_active"):
        with effect_guard(browser_db, work["job_id"], work["token"]):
            pytest.fail("revoked effect")
    assert recover(browser_db, now=datetime.now(UTC) + timedelta(minutes=20)) == 1
    assert run_once(browser_db) is None
    with browser_db() as s:
        held = s.scalar(select(BudgetReservation).where(BudgetReservation.kind == "submission"))
        assert held.status == "uncertain"
        assert current(s, budget)["state"] == "revoked"


def test_stop_and_invalid_campaign_activation(browser_db):
    budget, manifest, item = prepared(browser_db)
    with pytest.raises(ApplicationError, match="approval_mismatch"), browser_db.begin() as s:
        activate_local(s, budget, manifest, "0" * 64)
    production = manifest.model_copy(update={"mode": "production"})
    with pytest.raises(ApplicationError, match="not_authorized"), browser_db.begin() as s:
        activate_local(s, budget, production, production.fingerprint())
    with browser_db.begin() as s:
        activate_local(s, budget, manifest, manifest.fingerprint())
        c = control(s)
        set_stop(s, True, c.generation, reason="operator_stop")
    with pytest.raises(ApplicationError, match="browser_stopped"), browser_db.begin() as s:
        queue_application(s, **item)
