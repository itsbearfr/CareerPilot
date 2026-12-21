"""Disposable service-boundary races. All effects are local recording doubles."""

# ruff: noqa: F401,F811
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from app.applications.domain import ApplicationError, digest
from app.campaigns import execution
from app.campaigns.outreach import permission
from app.models import Application, ApplicationAttempt, BudgetReservation, QueueOutbox
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_models import Audit, Operation
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from test_application_postgres import db
from test_browser_worker import browser_db
from test_campaign_execution import setup as application
from test_campaign_outreach import BUDGET
from test_campaign_outreach import setup as campaign
from test_controlled_outreach_executor import (
    ACCOUNT,
    NOW,
    Provider,
    package,
    read_approval,
)
from test_controlled_outreach_executor import (
    db as mail_db,
)
from test_controlled_outreach_executor import (
    setup as pilot,
)

pytestmark = pytest.mark.integration


def reserve(sessions, contact, op):
    p = package(recipient=contact["recipient"], company_domain=contact["company_domain"])
    with sessions.begin() as s:
        approval = permission(s, BUDGET, p, op, contact_evidence=contact, now=NOW)
        return ledger.reserve(s, p, approval, NOW)


def test_new_trigger_identity_uses_original_operation(mail_db):
    contact = campaign(mail_db)[0]
    original = reserve(mail_db, contact, "first-invocation")
    replay = reserve(mail_db, contact, "different-invocation")
    assert replay["operation_id"] == original["operation_id"]
    assert replay["replayed_without_dispatch"] is True


def test_opt_out_at_dispatch_boundary(mail_db, monkeypatch):
    p, a = pilot(mail_db)
    original = ledger.event

    def last_moment(s, account, kind, *args, **kwargs):
        original(s, account, kind, *args, **kwargs)
        if kind == "dispatch_intent_committed":
            ledger.opt_out(s, account, p.recipient, NOW)

    monkeypatch.setattr(ledger, "event", last_moment)
    provider = Provider()
    result = ledger.dispatch(mail_db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    assert provider.post_count() == 0
    assert result["status"] == "uncertain"


def test_pre_effect_worker_recovery(browser_db):
    budget, _, scope, app_id = application(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    old = execution.start(browser_db, key)
    later = datetime.now(UTC) + timedelta(minutes=6)
    assert execution.recover(browser_db, now=later) == 1
    with browser_db() as s:
        row = s.get(QueueOutbox, key)
        assert row.payload["state"] == "awaiting_reclaim"
        assert s.scalar(select(BudgetReservation)).status == "pending"
    assert execution.start(browser_db, key) is None
    assert execution.recover(browser_db, now=later) == 0
    token = execution.reclaim(browser_db, key, now=later)
    assert token and token != old
    with pytest.raises(ApplicationError, match="fenced"):
        execution.finish(browser_db, key, old, "not_attempted")
    with pytest.raises(ApplicationError, match="fenced"):
        with execution.Guard(browser_db, key, old)():
            pytest.fail("old worker must not dispatch")
    with browser_db() as s:
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1
    execution.finish(browser_db, key, token, "not_attempted")


def race(function, items):
    gate = Barrier(len(items))

    def compete(item):
        gate.wait(timeout=15)
        return function(item)

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(compete, items))


def mail_counts(sessions, provider, operations, attempts, accepted):
    with sessions() as s:
        rows = s.scalars(select(Operation)).all()
        assert len(rows) == operations
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat()) == operations
        assert sum(o.status == "accepted" for o in rows) == accepted
        events = [a.data["kind"] for a in s.scalars(select(Audit))]
        assert events.count("reserved") == operations
        assert (
            sum(
                events.count(k)
                for k in ("gmail_acceptance_verified", "manual_acceptance_reconciled")
            )
            == accepted
        )
        assert all(o.data["delivery"] == "unknown" for o in rows)
    assert provider.post_count() == attempts


@pytest.mark.parametrize("first", ["typed", "manual", "hourly"])
def test_trigger_permutations_share_one_effect(mail_db, first):
    contact = campaign(mail_db, limit=1)[0]
    provider = Provider()

    def trigger(label):
        result = reserve(mail_db, contact, label + "-invocation")
        if result.get("replayed_without_dispatch"):
            return result
        return ledger.dispatch(
            mail_db, result["operation_id"], provider.adapter(), clock=lambda: NOW
        )

    labels = ["typed", "manual", "hourly"]
    # Choose the first admission deterministically, then race re-delivery and other IDs.
    admitted = reserve(mail_db, contact, first + "-invocation")
    results = race(trigger, [*labels, first])
    assert {r["operation_id"] for r in results} == {admitted["operation_id"]}
    assert trigger("restart")["status"] == "accepted"
    mail_counts(mail_db, provider, 1, 1, 1)


@pytest.mark.parametrize("limit,reverse", [(1, False), (1, True), (2, False)])
def test_independent_actions_and_final_slot(mail_db, limit, reverse):
    contacts = campaign(mail_db, limit=limit)
    attempts = []

    def compete(i):
        try:
            row = reserve(mail_db, contacts[i], "concurrent-" + str(i))
        except CommunicationError as e:
            assert "capacity" in str(e)
            return "full"
        provider = Provider()
        result = ledger.dispatch(
            mail_db, row["operation_id"], provider.adapter(), clock=lambda: NOW
        )
        attempts.append(provider.post_count())
        return result["status"]

    outcomes = race(compete, [1, 0] if reverse else [0, 1])
    assert sorted(outcomes) == ["accepted"] * limit + ["full"] * (2 - limit)
    assert sum(attempts) == limit
    with mail_db() as s:
        assert len(s.scalars(select(Operation)).all()) == limit
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat()) == limit


def test_recorded_acceptance_survives_lost_ack_and_restart(mail_db):
    _, a = pilot(mail_db)
    provider = Provider("crash")
    with pytest.raises(KeyboardInterrupt):
        ledger.dispatch(mail_db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    assert provider.sent_raw
    fresh = sessionmaker(mail_db.kw["bind"])
    with fresh.begin() as s:
        ledger.recover(s, ACCOUNT, NOW + timedelta(minutes=11))
    provider.failure = None
    assert (
        ledger.dispatch(
            fresh, a.operation_id, provider.adapter(), clock=lambda: NOW + timedelta(minutes=12)
        )["status"]
        == "uncertain"
    )
    mail_counts(fresh, provider, 1, 1, 0)
    later = NOW + timedelta(minutes=13)
    proof = read_approval().model_copy(
        update={"starts_at": later, "expires_at": later + timedelta(minutes=1)}
    )
    transport = provider.adapter()
    transport.clock = lambda: later
    for _ in range(2):
        assert (
            ledger.reconcile(fresh, a.operation_id, transport, proof, clock=lambda: later)["status"]
            == "accepted"
        )
    mail_counts(fresh, provider, 1, 1, 1)


def test_preflight_interruption_is_safe_to_resume(mail_db):
    _, a = pilot(mail_db)
    provider = Provider()
    with pytest.raises(ValueError):
        ledger.dispatch(mail_db, a.operation_id, provider.adapter(True), clock=lambda: NOW)
    mail_counts(mail_db, provider, 1, 0, 0)
    fresh = sessionmaker(mail_db.kw["bind"])
    assert (
        ledger.dispatch(
            fresh, a.operation_id, provider.adapter(), clock=lambda: NOW + timedelta(seconds=2)
        )["status"]
        == "accepted"
    )
    mail_counts(fresh, provider, 1, 1, 1)


def test_recovery_fences_inflight_receipt(mail_db):
    _, a = pilot(mail_db)
    provider = Provider()
    transport = provider.adapter()
    accept = transport.send

    def intervene(*args):
        receipt = accept(*args)
        with mail_db.begin() as s:
            ledger.recover(s, ACCOUNT, NOW)
        return receipt

    transport.send = intervene
    result = ledger.dispatch(mail_db, a.operation_id, transport, clock=lambda: NOW)
    assert result["status"] == "uncertain"
    mail_counts(mail_db, provider, 1, 1, 0)


@pytest.mark.parametrize("failure", ["stop", "revoke", "lease", "changed", "stale"])
def test_last_gate(mail_db, failure):
    from app.campaigns.store import revoke

    contact = campaign(mail_db)[0]
    row = reserve(mail_db, contact, "before-effect")
    provider = Provider()
    adapter = provider.adapter()
    old = adapter.prepare
    now = [NOW]

    def intervene(*args):
        old(*args)
        with mail_db.begin() as s:
            if failure == "stop":
                ledger.set_stop(s, ACCOUNT, now=NOW)
            elif failure == "revoke":
                revoke(s, BUDGET, 1, now=NOW)
            elif failure == "changed":
                op = s.get(Operation, row["operation_id"])
                op.data = {**op.data, "package": {**op.data["package"], "body": "changed"}}
            else:
                now[0] += timedelta(minutes=11 if failure == "lease" else 61)

    adapter.prepare = intervene
    with pytest.raises((ApplicationError, CommunicationError)):
        ledger.dispatch(mail_db, row["operation_id"], adapter, clock=lambda: now[0])
    mail_counts(mail_db, provider, 1, 0, 0)


def app_counts(sessions, status, results, attempts=1):
    from app.applications.budgets import usage

    with sessions() as s:
        rows = s.scalars(select(BudgetReservation)).all()
        assert len(rows) == attempts
        assert all(r.status == status for r in rows)
        assert usage(s, rows[0].budget_id, "submission", rows[0].local_day) == attempts
        assert len(s.scalars(select(ApplicationAttempt)).all()) == attempts
        outbox = s.scalars(select(QueueOutbox)).all()
        assert (
            sum(row.payload.get("_destination") == execution.DESTINATION for row in outbox)
            == attempts
        )
        assert (
            sum(row.payload.get("_destination") == "campaign.result" for row in outbox) == results
        )


def portal(sessions, key, token, attempts):
    preview = {"schema_sha256": digest("synthetic")}
    preview["sha256"] = digest(preview)
    execution.before_fill(sessions, key, token)
    execution.intent(sessions, key, token, preview)
    with execution.Guard(sessions, key, token)():
        attempts.append(key)
        with sessions() as s:
            row = s.get(QueueOutbox, key)
            evidence = dict(
                simulated=True,
                attempt_id=row.payload["attempt_id"],
                package_sha256=row.payload["scope"]["package_sha256"],
                authority_sha256=row.payload["authority"]["manifest_sha256"],
                preview_schema_sha256=preview["schema_sha256"],
                receipt_id="synthetic-only",
                confirmation_text="Fixture accepted",
                captured_at=datetime.now(UTC).isoformat(),
            )
            evidence["sha256"] = digest(evidence)
            return evidence


@pytest.mark.parametrize("lost", [False, True])
def test_application_triggers_and_reconciliation(browser_db, lost):
    budget, _, scope, app_id = application(browser_db)

    def trigger(_):
        key = execution.admit(browser_db, app_id, budget, scope)
        return key, execution.start(browser_db, key)

    claims = race(trigger, ["manual", "campaign", "worker"])
    assert len({k for k, _ in claims}) == 1
    [(key, token)] = [(k, t) for k, t in claims if t]
    attempts = []
    evidence = portal(browser_db, key, token, attempts)
    fresh = sessionmaker(browser_db.kw["bind"])
    if lost:
        later = datetime.now(UTC) + timedelta(minutes=10)
        outcomes = race(lambda _: execution.recover(fresh, now=later), [0, 1])
        assert sorted(outcomes) == [0, 1]
        assert execution.start(fresh, key) is None
        with pytest.raises(ApplicationError, match="fenced"):
            execution.finish(browser_db, key, token, "confirmed", evidence)
        app_counts(fresh, "uncertain", 1)
        proof = dict(
            source="user_reported",
            human_verified_receipt=True,
            note="Synthetic record",
            reference="https://example.invalid/fixture",
            happened_at=evidence["captured_at"],
        )
        for _ in range(2):
            with fresh.begin() as s:
                outcome = execution.reconcile(s, key, "synthetic-resolution", "submitted", proof)
                assert not outcome["provider_verified"]
        app_counts(fresh, "confirmed", 2)
    else:
        for _ in range(2):
            outcome = execution.finish(fresh, key, token, "confirmed", evidence)
            assert outcome["simulated"] and outcome["kind"] == "confirmed"
        app_counts(fresh, "confirmed", 1)
    assert trigger("restart") == (key, None)
    assert attempts == [key]
    assert execution.publish_results(fresh) == 1 + int(lost)
    assert execution.publish_results(fresh) == 0


@pytest.mark.parametrize("failure", ["stop", "change", "revoke", "missing_reservation"])
def test_application_gates_before_effect(browser_db, failure):
    from app.browser.control import set_stop
    from app.campaigns.store import revoke

    budget, _, scope, app_id = application(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    token = execution.start(browser_db, key)
    with browser_db.begin() as s:
        if failure == "stop":
            set_stop(s, True, execution.control(s).generation, reason="operator_stop")
        elif failure == "change":
            app = s.get(Application, app_id)
            app.package = {**app.package, "answers": []}
        elif failure == "revoke":
            revoke(s, budget, 1)
        else:
            s.scalar(select(BudgetReservation)).status = "released"
    attempts = []
    with pytest.raises(ApplicationError):
        portal(browser_db, key, token, attempts)
    assert not attempts


@pytest.mark.parametrize("fill", [False, True])
def test_uncertain_legacy_or_interrupted_fill_is_held(browser_db, fill):
    budget, _, scope, app_id = application(browser_db)
    key = execution.admit(browser_db, app_id, budget, scope)
    token = execution.start(browser_db, key)
    if fill:
        execution.before_fill(browser_db, key, token)
    else:
        with browser_db.begin() as s:
            row = execution.job(s, key)
            row.payload = {k: v for k, v in row.payload.items() if k != "effects_possible"}
    later = datetime.now(UTC) + timedelta(minutes=6)
    assert execution.recover(browser_db, now=later) == 1
    with pytest.raises(ApplicationError, match="reclaim_unavailable"):
        execution.reclaim(browser_db, key, now=later)
    app_counts(browser_db, "uncertain", 1)


def test_one_remaining_application_slot(browser_db):
    from app.applications.assisted import prepare
    from app.campaigns.store import activate_local

    budget, manifest, scope, app_id = application(browser_db)
    from app.applications.budgets import Limits, configure

    manifest.application_limit = 1
    with browser_db.begin() as s:
        configure(s, budget, Limits(submission=1), expected_version=1)
        activate_local(s, budget, manifest, manifest.fingerprint())
        original = s.get(Application, app_id).package
        other = {
            **original,
            "url": scope.url + "2",
            "company": "Another Synthetic Lab",
            "job_key": "different",
        }
        other.pop("package_hash")
        other["package_hash"] = digest(other)
        second = prepare(s, other, "prepare-second", candidate_ref=scope.candidate_ref)
    second_scope = scope.model_copy(
        update={"url": other["url"], "package_sha256": other["package_hash"]}
    )

    def admit(item):
        try:
            return execution.admit(browser_db, item[0], budget, item[1])
        except ApplicationError as exc:
            assert "capacity" in str(exc)

    admitted = race(admit, [(app_id, scope), (second["application_id"], second_scope)])
    [key] = [key for key in admitted if key]
    token = execution.start(browser_db, key)
    attempts = []
    proof = portal(browser_db, key, token, attempts)
    execution.finish(browser_db, key, token, "confirmed", proof)
    assert attempts == [key]
    app_counts(browser_db, "confirmed", 1)


@pytest.mark.parametrize("revoke", [False, True])
def test_chat_consent_after_monitoring(mail_db, browser_db, monkeypatch, revoke):
    from types import SimpleNamespace

    from app.campaigns import chat_outreach
    from app.repositories.planning import state

    contact = campaign(mail_db)[0]
    item = {
        "operation_id": "requested-chat-effect",
        "package": package(
            recipient=contact["recipient"], company_domain=contact["company_domain"]
        ).model_dump(mode="json"),
    }
    with browser_db.begin() as s:
        row = state(s)
        row.data = {**row.data, "outreach_candidates": [item]}
    request = chat_outreach.Request(
        operation_id=f"synthetic-chat-request-{revoke}", selection_hash=digest(item)
    )
    monkeypatch.setattr(
        chat_outreach, "plan", lambda host, req: {"selection_hash": digest(item), "_items": [item]}
    )
    provider = Provider()
    host = SimpleNamespace(
        sessions=browser_db,
        config={"workspace_outreach_commands_enabled": True, "monitoring_enabled": True},
        monitor=lambda: {"status": "complete", "coverage_gaps": 0},
    )

    def submit(selected):
        op = selected["operation_id"]
        p = package(**selected["package"])
        with mail_db.begin() as s:
            grant = permission(s, BUDGET, p, op, contact_evidence=contact, now=NOW)
            ledger.reserve(s, p, grant, NOW, chat_binding=selected["_chat_binding"])
        adapter = provider.adapter()
        original = adapter.prepare

        def intercept(*args):
            original(*args)
            if revoke:
                host.config["workspace_outreach_commands_enabled"] = False

        adapter.prepare = intercept
        return ledger.dispatch(
            mail_db,
            op,
            adapter,
            clock=lambda: NOW,
            verify_chat=lambda b: chat_outreach.check_request(host, b, op),
        )

    host.send_candidate = submit
    result = chat_outreach.execute(host, request)
    assert result["status"] == ("reconciliation_required" if revoke else "completed")
    chat_outreach.execute(host, request)
    mail_counts(mail_db, provider, 1, int(not revoke), int(not revoke))
    if revoke:
        with pytest.raises(CommunicationError, match="chat_revalidation_required"):
            ledger.dispatch(mail_db, item["operation_id"], provider.adapter(), clock=lambda: NOW)
        assert provider.post_count() == 0


def test_isolated_workspace_execution(mail_db, monkeypatch, tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from app.dashboard.ownership import provision_empty
    from app.workbench.accounts import Principal
    from sqlalchemy import create_engine
    from test_controlled_outreach_executor import CUTOVER, approval, baseline

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from workbench_demo import cluster

    # Distinct synthetic sender, database and controls. No product member gains execution access.
    _, a = pilot(mail_db)
    with cluster(tmp_path, 45449) as url:
        monkeypatch.setenv("OUTREACH_DATABASE_URL", url)
        engine = create_engine(url, hide_parameters=True)
        try:
            provision_empty(engine, Principal("owner-b", "other"))
            command.upgrade(Config("outreach_alembic.ini"), "head")
            other = sessionmaker(engine)
            b = baseline(account="separate@careerpilot.invalid")
            p = package(account=b.account)
            grant = approval(p, b)
            with other.begin() as s:
                ledger.baseline(s, b, NOW)
                ledger.set_stop(
                    s, b.account, False, expected_epoch=0, approval_hash=CUTOVER, now=NOW
                )
                ledger.reserve(s, p, grant, NOW)
            assert a.operation_id == grant.operation_id

            def dispatch(sessions):
                provider = Provider()
                for _ in range(2):
                    result = ledger.dispatch(
                        sessions, a.operation_id, provider.adapter(), clock=lambda: NOW
                    )
                    assert result["status"] == "accepted"
                return provider.post_count()

            assert race(dispatch, [mail_db, other]) == [1, 1]
            for sessions, account in [(mail_db, ACCOUNT), (other, b.account)]:
                with sessions() as s:
                    assert ledger.usage(s, account, b.day) == 1
                    assert len(s.scalars(select(Operation)).all()) == 1
        finally:
            engine.dispose()
