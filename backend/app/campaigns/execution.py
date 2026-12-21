"""Campaign-owned execution bridge using the existing canonical ledger and STOP.

Not installed in the running review service. No method here activates a campaign or
clears STOP. Production admission needs an independently installed standing grant.
The same code is verified using synthetic assisted packages in disposable PostgreSQL.
"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.applications.budgets import usage
from app.applications.domain import Owner, Status, digest, require_transition
from app.applications.service import record
from app.campaigns.authorization import ApplicationScope, require, validate_application
from app.campaigns.store import authority
from app.models import (
    Application,
    ApplicationAttempt,
    BudgetReservation,
    CampaignBudget,
    QueueInbox,
    QueueOutbox,
)

DESTINATION = "campaign.browser"


def control(session):
    url = session.get_bind().url
    if url.database in {"careerpilot_test", "careerpilot_mvp_test"}:
        from app.browser.control import control as local_control

        return local_control(session)
    require(
        url.database == "careerpilot_applications" and url.host in {"localhost", "127.0.0.1"},
        "campaign_execution_database_required",
    )
    require(
        session.scalar(text("select current_database()")) == url.database,
        "campaign_database_mismatch",
    )
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('campaign-execution',0))"))
    return session.execute(text("SELECT * FROM application_execution.control FOR UPDATE")).one()


def validate(session, app, scope, binding, now):
    manifest, fence = authority(session, binding["budget_id"], "apply", now, binding)
    real = session.get_bind().url.database == "careerpilot_applications"
    require(
        manifest.mode == ("production" if real else "local_verification"), "campaign_mode_mismatch"
    )
    require(app.mode == "assisted" and app.owner == "careerpilot", "canonical_application_required")
    p = app.package
    require(
        p
        and p.get("package_hash")
        == digest({k: v for k, v in p.items() if k != "package_hash"})
        == scope.package_sha256,
        "package_integrity_changed",
    )
    require(
        app.candidate_ref == scope.candidate_ref
        and app.application_url == scope.url
        and app.title == scope.role
        and not app.blockers,
        "application_scope_changed",
    )
    require(
        p.get("resume", {}).get("sha256") == scope.resume_sha256, "resume_package_binding_changed"
    )
    require(
        scope.answers == {a["key"]: a["text"] for a in p.get("answers", [])}
        and not any(a.get("requires_confirmation") for a in p.get("answers", []))
        and p.get("consents", []) == scope.declarations,
        "application_answers_unconfirmed",
    )
    validate_application(manifest, scope, now)
    return manifest, fence


def submission_limit(s, budget_id, manifest):
    # authority() holds the canonical budget lock. A lower configured ceiling still applies.
    budget = s.get(CampaignBudget, budget_id)
    return min(manifest.application_limit, budget.config["submission"])


def admit(sessions, application_id, budget_id, scope, *, now=None):
    now = now or datetime.now(UTC)
    with sessions.begin() as s:
        c = control(s)
        require(not c.stopped, "campaign_stop_active")
        app = s.scalar(
            select(Application).where(Application.id == application_id).with_for_update()
        )
        require(app is not None, "application_missing")
        _, binding = authority(s, budget_id, "apply", now)
        manifest, _ = validate(s, app, scope, binding, now)
        key = "campaign:" + digest([app.id, scope.package_sha256])[:40]
        old = s.get(QueueOutbox, key)
        if old:
            require(
                old.payload["scope"] == scope.model_dump(mode="json"), "dispatch_replay_conflict"
            )
            return key
        require(app.status == Status.PREPARED, "application_not_ready_or_duplicate")
        from sqlalchemy import func

        conflict = s.scalar(
            select(Application.id)
            .where(
                Application.id != app.id,
                Application.candidate_ref == app.candidate_ref,
                func.lower(Application.company) == app.company.lower(),
                func.lower(Application.title) == app.title.lower(),
                Application.status.in_(
                    [
                        "processing",
                        "submitted",
                        "needs_verification",
                        "assessment",
                        "interview",
                        "offer",
                    ]
                ),
            )
            .limit(1)
        )
        require(conflict is None, "equivalent_application_history_conflict")
        day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        require(
            usage(s, budget_id, "submission", day) < submission_limit(s, budget_id, manifest),
            "campaign_capacity_exhausted",
        )
        # No global-capacity claim. Unknown historical Bear activity is not reset or spent.
        attempt_id = str(uuid4())
        require_transition(app.status, Status.APPROVED)
        app.approved_hash = scope.package_sha256
        before, app.status = app.status, Status.APPROVED
        app.version += 1
        record(
            s,
            app,
            key + ":approve",
            digest(binding),
            Owner.CAREERPILOT,
            "campaign_approval",
            before,
            now,
            extras={"campaign_authority": binding},
            outbox_destination="campaign.audit",
        )
        require_transition(app.status, Status.PROCESSING)
        before, app.status = app.status, Status.PROCESSING
        app.version += 1
        attempt = ApplicationAttempt(
            id=attempt_id,
            application_id=app.id,
            owner="careerpilot",
            package_hash=scope.package_sha256,
            status="processing",
            claimed_at=now,
            lease_until=now + timedelta(minutes=5),
        )
        s.add(attempt)
        s.add(
            BudgetReservation(
                id=str(uuid4()),
                budget_id=budget_id,
                kind="submission",
                work_key=app.id + ":" + attempt_id,
                owner="careerpilot",
                local_day=day,
                status="pending",
                created_at=now,
                history=[{"status": "pending", "authority": binding, "at": now.isoformat()}],
            )
        )
        s.flush()
        record(
            s,
            app,
            key + ":claim",
            digest(scope.model_dump(mode="json")),
            Owner.CAREERPILOT,
            "claim",
            before,
            now,
            extras={"attempt_id": attempt_id},
            outbox_destination="campaign.audit",
        )
        s.add(
            QueueOutbox(
                id=key,
                application_id=app.id,
                version=app.version,
                attempts=0,
                delivered=False,
                payload={
                    "_destination": DESTINATION,
                    "state": "queued",
                    "attempt_id": attempt_id,
                    "authority": binding,
                    "scope": scope.model_dump(mode="json"),
                    "control_generation": c.generation,
                    "dispatch_started": None,
                    "effects_possible": False,
                    "worker_token": None,
                },
            )
        )
        return key


def job(session, key):
    row = session.scalar(select(QueueOutbox).where(QueueOutbox.id == key).with_for_update())
    require(
        row is not None and row.payload.get("_destination") == DESTINATION, "campaign_job_missing"
    )
    return row


def check_work(session, row, now):
    c = control(session)
    require(
        not c.stopped and c.generation == row.payload["control_generation"],
        "campaign_stopped_or_fenced",
    )
    app = session.scalar(
        select(Application).where(Application.id == row.application_id).with_for_update()
    )
    attempt = session.get(ApplicationAttempt, row.payload["attempt_id"])
    scope = ApplicationScope.model_validate(row.payload["scope"])
    manifest, _ = validate(session, app, scope, row.payload["authority"], now)
    require(
        app.status == "processing"
        and app.version == row.version
        and app.approved_hash == attempt.package_hash == scope.package_sha256
        and attempt.owner == "careerpilot"
        and attempt.status == "processing"
        and attempt.lease_until > now,
        "campaign_claim_invalid",
    )
    held = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.budget_id == row.payload["authority"]["budget_id"],
            BudgetReservation.kind == "submission",
            BudgetReservation.work_key == app.id + ":" + attempt.id,
        )
    )
    require(
        held is not None and held.status == "pending" and held.owner == "careerpilot",
        "campaign_reservation_missing",
    )
    day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    require(
        usage(session, held.budget_id, "submission", day)
        <= submission_limit(session, held.budget_id, manifest),
        "campaign_capacity_exhausted",
    )
    return app, attempt, held, manifest


def start(sessions, key):
    with sessions.begin() as s:
        control(s)
        row = job(s, key)
        if row.payload["state"] != "queued":
            return None
        check_work(s, row, datetime.now(UTC))
        token = str(uuid4())
        row.attempts += 1
        row.payload = {**row.payload, "state": "running", "worker_token": token}
        return token


def reclaim(sessions, key, *, now=None):
    """Explicit recovery of a proven pre-effect claim, under the same authority."""
    now = now or datetime.now(UTC)
    with sessions.begin() as s:
        control(s)
        row = job(s, key)
        require(
            row.payload["state"] == "awaiting_reclaim"
            and not row.delivered
            and row.payload.get("effects_possible") is False
            and row.payload["dispatch_started"] is None,
            "campaign_reclaim_unavailable",
        )
        attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
        require(attempt.lease_until <= now, "claim_not_expired")
        attempt.lease_until = now + timedelta(minutes=5)
        check_work(s, row, now)
        token = str(uuid4())
        row.attempts += 1
        row.payload = {
            **row.payload,
            "state": "running",
            "worker_token": token,
            "reclaimed_at": now.isoformat(),
        }
        return token


def before_fill(sessions, key, token):
    """Persist the boundary before enabling even autosaves or attachment uploads."""
    with sessions.begin() as s:
        control(s)
        row = job(s, key)
        require(
            token and row.payload["state"] == "running" and row.payload["worker_token"] == token,
            "campaign_worker_fenced",
        )
        check_work(s, row, datetime.now(UTC))
        row.payload = {**row.payload, "effects_possible": True}


class Guard:
    """Reentrant for synchronous browser route callbacks; STOP lock covers bounded actions."""

    def __init__(self, sessions, key, token):
        self.sessions, self.key, self.token, self.active = sessions, key, token, None

    @contextmanager
    def __call__(self):
        if self.active is not None:
            check_work(self.active, job(self.active, self.key), datetime.now(UTC))
            yield
            return
        with self.sessions.begin() as s:
            control(s)
            row = job(s, self.key)
            require(
                row.payload["state"] == "running" and row.payload["worker_token"] == self.token,
                "campaign_worker_fenced",
            )
            check_work(s, row, datetime.now(UTC))
            self.active = s
            try:
                yield
            finally:
                self.active = None


def intent(sessions, key, token, preview):
    with Guard(sessions, key, token)():
        pass
    with sessions.begin() as s:
        control(s)
        row = job(s, key)
        check_work(s, row, datetime.now(UTC))
        require(
            row.payload["worker_token"] == token and row.payload["dispatch_started"] is None,
            "dispatch_already_started",
        )
        require(
            preview["sha256"] == digest({k: v for k, v in preview.items() if k != "sha256"}),
            "final_preview_modified",
        )
        row.payload = {
            **row.payload,
            "effects_possible": True,
            "dispatch_started": datetime.now(UTC).isoformat(),
            "preview": preview,
        }


def finish(sessions, key, token, kind, evidence=None):
    require(
        kind in {"confirmed", "uncertain", "manual_required", "not_attempted"}, "invalid_result"
    )
    with sessions.begin() as s:
        control(s)  # Reconcile even after STOP/revocation; never execute another action.
        row = job(s, key)
        require(token and row.payload["worker_token"] == token, "campaign_worker_fenced")
        if not row.delivered:
            attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
            require(
                row.payload["state"] == "running" and attempt.lease_until > datetime.now(UTC),
                "campaign_worker_fenced",
            )
        return _finish(s, row, key, kind, evidence)


def _finish(s, row, key, kind, evidence=None):
    fingerprint = digest([kind, evidence])
    if row.delivered:
        require(row.payload["result_hash"] == fingerprint, "result_replay_conflict")
        return row.payload["result"]
    app = s.scalar(
        select(Application).where(Application.id == row.application_id).with_for_update()
    )
    attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
    require(app.status == "processing" and app.version == row.version, "claim_state_conflict")
    held = s.scalar(
        select(BudgetReservation).where(
            BudgetReservation.work_key == app.id + ":" + attempt.id,
            BudgetReservation.budget_id == row.payload["authority"]["budget_id"],
        )
    )
    require(held is not None, "reservation_missing")
    real = s.get_bind().url.database == "careerpilot_applications"
    if kind == "confirmed":
        require(
            row.payload["dispatch_started"] is not None
            and evidence
            and evidence.get("simulated") is not real
            and evidence.get("attempt_id") == attempt.id
            and evidence.get("package_sha256") == attempt.package_hash
            and evidence.get("authority_sha256") == row.payload["authority"]["manifest_sha256"]
            and evidence.get("preview_schema_sha256") == row.payload["preview"].get("schema_sha256")
            and evidence.get("receipt_id")
            and evidence.get("confirmation_text")
            and evidence.get("sha256")
            == digest({k: v for k, v in evidence.items() if k != "sha256"}),
            "submission_evidence_invalid",
        )
        captured = datetime.fromisoformat(evidence["captured_at"])
        require(
            datetime.fromisoformat(row.payload["dispatch_started"])
            <= captured
            <= datetime.now(UTC),
            "submission_evidence_time_invalid",
        )
        kind, status, reservation = "confirmed", "submitted", "confirmed"
    elif row.payload["dispatch_started"] is not None or kind == "uncertain":
        kind, status, reservation = "uncertain", "needs_verification", "uncertain"
    else:
        status, reservation = "blocked", "failed"
    require_transition(app.status, status)
    before, app.status = app.status, status
    app.version += 1
    now = datetime.now(UTC)
    app.submitted_at = now if kind == "confirmed" else None
    app.next_action = (
        "monitor"
        if kind == "confirmed"
        else "manual_reconciliation"
        if kind == "uncertain"
        else "campaign_intervention"
    )
    attempt.status, attempt.evidence, attempt.finished_at = (
        "uncertain" if kind == "uncertain" else "submitted" if kind == "confirmed" else "blocked",
        evidence,
        now,
    )
    held.status = reservation
    held.resolved_day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    held.history = [
        *held.history,
        {"status": reservation, "at": now.isoformat(), "evidence_sha256": digest(evidence)},
    ]
    result = {
        "kind": kind,
        "application_status": status,
        "simulated": not real,
        "evidence_sha256": digest(evidence),
        "automatic_retry": False,
    }
    row.payload = {**row.payload, "state": kind, "result": result, "result_hash": fingerprint}
    row.delivered = True
    record(
        s,
        app,
        key + ":result",
        fingerprint,
        Owner.CAREERPILOT,
        "result",
        before,
        now,
        extras=result,
        outbox_destination="campaign.result",
    )
    return result


def reconcile(session, key, event_id, outcome, evidence, *, request_fingerprint=None):
    """Human-attested resolution of one uncertain attempt; never dispatch or retry.

    Retain the original uncertain event and reservation identity. This is attributed
    human evidence, not a claim that CareerPilot independently queried the employer.
    """
    control(session)
    row = job(session, key)
    require(outcome in {"submitted", "not_submitted"}, "reconciliation_outcome_required")
    require(
        evidence.get("human_verified_receipt") is True
        and evidence.get("reference")
        and evidence.get("note")
        and evidence.get("source") == "user_reported",
        "verified_reconciliation_evidence_required",
    )
    fingerprint = request_fingerprint or digest([key, outcome, evidence])
    previous = row.payload.get("reconciliation")
    if previous:
        require(
            previous["event_id"] == event_id and previous["fingerprint"] == fingerprint,
            "reconciliation_replay_conflict",
        )
        return previous["result"]
    require(row.delivered and row.payload["state"] == "uncertain", "uncertain_attempt_required")
    app = session.scalar(
        select(Application).where(Application.id == row.application_id).with_for_update()
    )
    attempt = session.get(ApplicationAttempt, row.payload["attempt_id"])
    require(app.status == "needs_verification", "reconciliation_state_conflict")
    held = session.scalar(
        select(BudgetReservation)
        .where(
            BudgetReservation.budget_id == row.payload["authority"]["budget_id"],
            BudgetReservation.work_key == app.id + ":" + attempt.id,
        )
        .with_for_update()
    )
    require(held is not None and held.status == "uncertain", "uncertain_reservation_required")
    now = datetime.now(UTC)
    happened = datetime.fromisoformat(evidence["happened_at"])
    require(happened.tzinfo is not None and happened <= now, "invalid_reconciliation_time")
    status = "submitted" if outcome == "submitted" else "failed"
    require_transition(app.status, status)
    before, app.status = app.status, status
    app.version += 1
    app.submitted_at = happened if status == "submitted" else None
    app.next_action = "monitor" if status == "submitted" else "manual_review_no_automatic_retry"
    bound = {
        **evidence,
        "attempt_id": attempt.id,
        "package_sha256": attempt.package_hash,
        "authority_sha256": row.payload["authority"]["manifest_sha256"],
        "provider_verified": False,
        "simulated": session.get_bind().url.database != "careerpilot_applications",
    }
    attempt.status, attempt.finished_at = status, now
    attempt.evidence = {"original": attempt.evidence, "manual_reconciliation": bound}
    held.status = "confirmed" if status == "submitted" else "released"
    held.resolved_day = happened.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    held.history = [
        *held.history,
        {
            "status": held.status,
            "at": now.isoformat(),
            "evidence_sha256": digest(bound),
            "source": "human_reconciliation",
            "automatic_retry": False,
        },
    ]
    result = {
        "kind": outcome,
        "application_status": status,
        "simulated": bound["simulated"],
        "provider_verified": False,
        "automatic_retry": False,
        "evidence_sha256": digest(bound),
    }
    row.payload = {
        **row.payload,
        "reconciliation": {
            "event_id": event_id,
            "fingerprint": fingerprint,
            "result": result,
        },
    }
    record(
        session,
        app,
        event_id,
        fingerprint,
        Owner.MANUAL,
        "reconciliation",
        before,
        now,
        extras={**result, "evidence": bound},
        outbox_destination="campaign.result",
    )
    return result


def recover(sessions, *, now=None):
    now = now or datetime.now(UTC)
    count = 0
    with sessions.begin() as s:
        control(s)
        rows = s.scalars(
            select(QueueOutbox)
            .where(
                QueueOutbox.payload["_destination"].as_string() == DESTINATION,
                QueueOutbox.delivered.is_(False),
            )
            .order_by(QueueOutbox.id)
            .with_for_update()
        ).all()
        for row in rows:
            if row.payload["state"] == "awaiting_reclaim":
                continue
            attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
            if attempt.lease_until > now:
                continue
            count += 1
            safe = (
                row.payload["state"] in {"queued", "running"}
                and row.payload.get("effects_possible") is False
                and row.payload["dispatch_started"] is None
            )
            row.payload = {**row.payload, "worker_token": None, "fenced_at": now.isoformat()}
            if safe:
                row.payload = {**row.payload, "state": "awaiting_reclaim"}
            else:
                # Missing markers from older workers carry no proof of safety.
                _finish(s, row, row.id, "uncertain")
    return count


def publish_results(sessions):
    """Idempotent internal result delivery only. No email, Sheet or notification transport."""
    with sessions.begin() as s:
        control(s)
        count = 0
        for row in s.scalars(
            select(QueueOutbox)
            .where(
                QueueOutbox.payload["_destination"].as_string() == "campaign.result",
                QueueOutbox.delivered.is_(False),
            )
            .limit(100)
            .with_for_update(skip_locked=True)
        ):
            identity = "campaignpub:" + row.id
            fingerprint = digest(row.payload)
            old = s.get(QueueInbox, identity)
            if old:
                require(old.fingerprint == fingerprint, "campaign_publication_conflict")
            else:
                s.add(
                    QueueInbox(
                        event_id=identity,
                        fingerprint=fingerprint,
                        outcome="applied",
                        received_at=datetime.now(UTC),
                    )
                )
            row.delivered, row.attempts = True, row.attempts + 1
            count += 1
        return count
