from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import Field
from sqlalchemy import or_, select, text

from app.applications.budgets import bound_budget, reserve, settle
from app.applications.domain import (
    ApplicationError,
    NewApplication,
    Owner,
    Status,
    digest,
    require_sandbox,
    require_transition,
)
from app.applications.preparation import (
    Package,
    Question,
    Resume,
    SandboxDocumentImporter,
    prepare,
)
from app.matching.schemas import JobRequirements, StrictModel
from app.models import Application, ApplicationAttempt, ApplicationHistory, QueueOutbox


class PreparationInput(StrictModel):
    bundle: dict
    snapshots: dict
    job: JobRequirements
    family: Literal["ai", "sde"]
    resumes: list[Resume]
    questions: list[Question]
    duplicate_checked: bool = False


class Receipt(StrictModel):
    application_id: str
    attempt_id: str
    kind: Literal["employer_receipt", "verified_not_submitted"]
    reference: str = Field(pattern=r"^sandbox://evidence/[a-zA-Z0-9/_-]+$")
    receipt_id: str = Field(min_length=1, max_length=100)
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    captured_at: datetime
    verified: bool = False
    simulated: Literal[True] = True


class Command(StrictModel):
    event_id: str = Field(pattern=r"^[a-zA-Z0-9:_-]{1,80}$")
    expected_version: int = Field(ge=1)
    actor: Owner
    action: Literal[
        "transition", "prepare", "approve", "assign", "claim", "result", "expire", "resolve"
    ]
    target: Status | None = None
    owner: Owner | None = None
    preparation: PreparationInput | None = None
    package_hash: str | None = None
    attempt_id: str | None = None
    outcome: Literal["submitted", "failed", "blocked", "uncertain"] | None = None
    evidence: Receipt | None = None
    confirmed_no_submission: bool = False
    reason: str = Field(default="", pattern=r"^[a-z0-9_:-]{0,100}$")


def snapshot(app: Application) -> dict:
    return {
        "application_id": app.id,
        "candidate_ref": app.candidate_ref,
        "campaign_ref": app.campaign_ref,
        "job_key": app.job_key,
        "company": app.company,
        "title": app.title,
        "application_url": app.application_url,
        "owner": app.owner,
        "status": app.status,
        "version": app.version,
        "mode": app.mode,
        "blockers": app.blockers,
        "next_action": app.next_action,
        "package_hash": app.package.get("package_hash") if app.package else None,
        "package_ref": "sandbox://packages/" + app.id if app.package else None,
        "eligibility": app.package.get("eligibility") if app.package else None,
        "score": app.package.get("score") if app.package else None,
        "resume_version": (app.package.get("resume") or {}).get("version") if app.package else None,
        "created_at": app.created_at.isoformat(),
        "updated_at": app.updated_at.isoformat(),
        "submitted_at": app.submitted_at.isoformat() if app.submitted_at else None,
    }


def event_lock(session, event_id):
    # Serialize replay of the same event, even when maliciously reused for another application.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": "application-event:" + event_id},
    )


def record(
    session,
    app,
    event_id,
    fingerprint,
    actor,
    action,
    before,
    now,
    extras=None,
    outbox_destination="sheets",
):
    app.updated_at = now
    latest = session.scalar(
        select(ApplicationAttempt)
        .where(ApplicationAttempt.application_id == app.id)
        .order_by(ApplicationAttempt.claimed_at.desc(), ApplicationAttempt.id.desc())
        .limit(1)
    )
    if extras and extras.get("attempt_id"):
        latest = session.get(ApplicationAttempt, extras["attempt_id"])
    attempt_data = (
        {
            "attempt_id": latest.id,
            "lease_until": latest.lease_until.isoformat(),
            "submission_evidence": latest.evidence,
        }
        if latest
        else {}
    )
    result = {**snapshot(app), **attempt_data, **(extras or {})}
    session.add(
        ApplicationHistory(
            event_id=event_id,
            application_id=app.id,
            fingerprint=fingerprint,
            actor=actor,
            action=action,
            from_status=before,
            to_status=app.status,
            version=app.version,
            occurred_at=now,
            result=result,
        )
    )
    # Both history and outbox are committed with the application mutation.
    session.add(
        QueueOutbox(
            id=event_id,
            application_id=app.id,
            version=app.version,
            payload=result
            if outbox_destination == "sheets"
            else {**result, "_destination": outbox_destination},
            delivered=False,
            attempts=0,
        )
    )
    session.flush()
    return result


def replay(session, event_id, fingerprint):
    old = session.get(ApplicationHistory, event_id)
    if old:
        if old.fingerprint != fingerprint:
            raise ApplicationError("idempotency_key_reused")
        return old.result
    return None


def create_application(session, data: NewApplication, event_id: str, now=None):
    require_sandbox(data.mode)
    now = now or datetime.now(UTC)
    fingerprint = digest({"create": data.model_dump(mode="json")})
    event_lock(session, event_id)
    if old := replay(session, event_id, fingerprint):
        return old
    # Candidate-wide lock is deliberately simple for this small sandbox workload.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": "application-candidate:" + data.candidate_ref},
    )
    url_hash = digest(data.application_url)
    existing = session.scalars(
        select(Application).where(
            Application.candidate_ref == data.candidate_ref,
            or_(Application.job_key == data.job_key, Application.url_hash == url_hash),
        )
    ).all()
    if existing:
        # Never guess which source identity to merge. The existing row blocks creation.
        raise ApplicationError("duplicate_application")
    app = Application(
        id=str(uuid4()),
        **data.model_dump(mode="json"),
        url_hash=url_hash,
        status=Status.DISCOVERED,
        version=1,
        blockers=[],
        next_action="evaluate",
        created_at=now,
        updated_at=now,
    )
    session.add(app)
    session.flush()
    return record(session, app, event_id, fingerprint, Owner.CAREERPILOT, "create", None, now)


def receipt_valid(receipt, app, attempt, now, kind):
    return (
        receipt is not None
        and receipt.verified
        and receipt.simulated
        and receipt.application_id == app.id
        and receipt.attempt_id == attempt.id
        and receipt.kind == kind
        and receipt.captured_at.tzinfo is not None
        and attempt.claimed_at <= receipt.captured_at <= now
    )


def execute(
    session, application_id: str, command: Command, now=None, *, outbox_destination="sheets"
):
    require_sandbox()
    now = now or datetime.now(UTC)
    fingerprint = digest({"application_id": application_id, **command.model_dump(mode="json")})
    event_lock(session, command.event_id)
    if old := replay(session, command.event_id, fingerprint):
        return old
    app = session.scalar(
        select(Application).where(Application.id == application_id).with_for_update()
    )
    if app is None:
        raise ApplicationError("application_not_found")
    if app.mode != "sandbox":
        raise ApplicationError("sandbox_command_cannot_mutate_assisted_application")
    if app.version != command.expected_version:
        raise ApplicationError("stale_version")
    before = app.status
    extra = {}
    budget_id = bound_budget(session, app.campaign_ref)
    preparation_reservations = []

    def move(target):
        require_transition(app.status, target)
        app.status = target

    if command.action == "transition":
        if command.target is None:
            raise ApplicationError("target_required")
        # Key lifecycle milestones cannot be reached by generic status edits.
        protected = {
            Status.ELIGIBLE,
            Status.INELIGIBLE,
            Status.NEEDS_INFORMATION,
            Status.PREPARED,
            Status.APPROVED,
            Status.PROCESSING,
            Status.SUBMITTED,
            Status.NEEDS_VERIFICATION,
            Status.FAILED,
        }
        if command.target in protected or app.status in {
            Status.PROCESSING,
            Status.NEEDS_VERIFICATION,
        }:
            raise ApplicationError("dedicated_command_required")
        if command.actor != Owner.MANUAL:
            raise ApplicationError("manual_transition_required")
        if app.status in {Status.FAILED, Status.BLOCKED} and command.target == Status.EVALUATING:
            if not command.reason:
                raise ApplicationError("retry_review_reason_required")
        move(command.target)
        if command.target == Status.BLOCKED:
            if not command.reason:
                raise ApplicationError("blocker_reason_required")
            app.blockers = [command.reason]
        if command.target == Status.EVALUATING:
            app.package, app.approved_hash, app.blockers = None, None, []
    elif command.action == "prepare":
        if command.actor not in {Owner.CAREERPILOT, Owner.MANUAL}:
            raise ApplicationError("preparation_actor_not_allowed")
        if app.status not in {Status.EVALUATING, Status.ELIGIBLE} or command.preparation is None:
            raise ApplicationError("preparation_not_allowed")
        p = command.preparation
        if budget_id:
            for kind in ("eligibility", "preparation"):
                preparation_reservations.append(
                    reserve(
                        session,
                        budget_id,
                        kind,
                        app.id + ":" + command.event_id,
                        command.actor,
                        now,
                    )
                )
        bundle = SandboxDocumentImporter().load(p.bundle, p.snapshots, now)
        if (
            bundle.candidate.candidate_ref != app.candidate_ref
            or bundle.campaign.campaign_id != app.campaign_ref
            or p.job.job_ref != app.job_key
        ):
            raise ApplicationError("package_identity_mismatch")
        package = prepare(
            bundle, p.snapshots, p.job, p.family, p.resumes, p.questions, now, p.duplicate_checked
        )
        app.package = package.model_dump(mode="json")
        app.approved_hash = None
        app.blockers = package.blockers
        target = (
            Status.INELIGIBLE
            if package.eligibility == "ineligible"
            else Status.NEEDS_INFORMATION
            if package.blockers
            else Status.ELIGIBLE
        )
        if app.status == Status.ELIGIBLE and target == Status.INELIGIBLE:
            # Re-evaluation must be explicit; do not mutate an eligible decision silently.
            raise ApplicationError("reevaluation_required")
        if target != app.status:
            move(target)
        if target == Status.ELIGIBLE:
            # Persist eligibility and preparation as separate auditable versions.
            app.version += 1
            record(
                session,
                app,
                command.event_id + ":eligible",
                fingerprint,
                command.actor,
                "eligibility",
                before,
                now,
                outbox_destination=outbox_destination,
            )
            before = app.status
            move(Status.PREPARED)
    elif command.action == "approve":
        if command.actor != Owner.MANUAL or not app.package:
            raise ApplicationError("manual_package_approval_required")
        package = Package.model_validate(app.package)
        if (
            package.blockers
            or package.eligibility != "eligible"
            or package.package_hash != package.content_hash()
            or command.package_hash != package.package_hash
            or package.expires_at <= now
        ):
            raise ApplicationError("package_not_approvable")
        move(Status.APPROVED)
        app.approved_hash = package.package_hash
    elif command.action == "assign":
        if (
            command.actor != Owner.MANUAL
            or command.owner is None
            or app.status
            not in {
                Status.DISCOVERED,
                Status.EVALUATING,
                Status.ELIGIBLE,
                Status.PREPARED,
                Status.NEEDS_INFORMATION,
            }
        ):
            raise ApplicationError("ownership_change_not_allowed")
        app.owner = command.owner
        app.approved_hash = None
    elif command.action == "claim":
        if command.actor != app.owner or not app.package:
            raise ApplicationError("owner_mismatch")
        package = Package.model_validate(app.package)
        if (
            app.approved_hash != package.package_hash
            or package.content_hash() != app.approved_hash
            or command.package_hash != app.approved_hash
            or package.expires_at <= now
        ):
            raise ApplicationError("approved_package_required")
        move(Status.PROCESSING)
        attempt = ApplicationAttempt(
            id=str(uuid4()),
            application_id=app.id,
            owner=app.owner,
            package_hash=app.approved_hash,
            status="processing",
            claimed_at=now,
            lease_until=now + timedelta(minutes=15),
        )
        session.add(attempt)
        if budget_id:
            reserve(session, budget_id, "submission", app.id + ":" + attempt.id, app.owner, now)
        extra = {"attempt_id": attempt.id, "lease_until": attempt.lease_until.isoformat()}
    elif command.action in {"result", "expire", "resolve"}:
        attempt = session.get(ApplicationAttempt, command.attempt_id or "")
        if attempt is None or attempt.application_id != app.id:
            raise ApplicationError("attempt_mismatch")
        if command.action == "expire":
            if app.status != Status.PROCESSING or attempt.lease_until > now:
                raise ApplicationError("claim_not_expired")
            target = Status.NEEDS_VERIFICATION
        elif command.action == "resolve":
            if command.actor != Owner.MANUAL or app.status != Status.NEEDS_VERIFICATION:
                raise ApplicationError("manual_reconciliation_required")
            kind = (
                "employer_receipt" if command.outcome == "submitted" else "verified_not_submitted"
            )
            if command.outcome not in {"submitted", "failed"} or not receipt_valid(
                command.evidence, app, attempt, now, kind
            ):
                raise ApplicationError("verified_reconciliation_evidence_required")
            target = Status.SUBMITTED if command.outcome == "submitted" else Status.FAILED
        else:
            if command.actor != attempt.owner or app.status != Status.PROCESSING:
                raise ApplicationError("result_owner_or_state_mismatch")
            if attempt.lease_until <= now:
                target = Status.NEEDS_VERIFICATION
            elif command.outcome == "submitted" and receipt_valid(
                command.evidence, app, attempt, now, "employer_receipt"
            ):
                target = Status.SUBMITTED
            elif (
                command.outcome in {"failed", "blocked"}
                and command.confirmed_no_submission
                and command.reason
            ):
                target = Status(command.outcome)
            else:
                target = Status.NEEDS_VERIFICATION
        move(target)
        attempt.status = "uncertain" if target == Status.NEEDS_VERIFICATION else target
        if budget_id:
            reservation = reserve(
                session, budget_id, "submission", app.id + ":" + attempt.id, attempt.owner, now
            )
            settle(
                session,
                reservation.id,
                "uncertain"
                if target == Status.NEEDS_VERIFICATION
                else "confirmed"
                if target == Status.SUBMITTED
                else "failed",
                command.evidence.reference
                if command.evidence
                else "sandbox://application-history/" + command.event_id,
                manual=command.action == "resolve",
                now=now,
            )
        attempt.finished_at = None if target == Status.NEEDS_VERIFICATION else now
        attempt.error_code = command.reason or (
            "submission_unverified" if target == Status.NEEDS_VERIFICATION else None
        )
        if command.evidence:
            attempt.evidence = command.evidence.model_dump(mode="json")
        app.blockers = [attempt.error_code] if attempt.error_code else []
        if target == Status.SUBMITTED:
            app.submitted_at = now
        extra = {"attempt_id": attempt.id, "submission_evidence": attempt.evidence}
    else:
        raise ApplicationError("unknown_command")
    app.next_action = {
        Status.APPROVED: "await_owner_claim",
        Status.PROCESSING: "await_result",
        Status.NEEDS_VERIFICATION: "manual_reconcile_no_retry",
        Status.SUBMITTED: "await_response",
        Status.PREPARED: "manual_package_review",
    }.get(app.status, "review")
    app.version += 1
    for reservation in preparation_reservations:
        settle(
            session,
            reservation.id,
            "confirmed",
            "sandbox://evaluation/" + command.event_id,
            now=now,
        )
    return record(
        session,
        app,
        command.event_id,
        fingerprint,
        command.actor,
        command.action,
        before,
        now,
        extra,
        outbox_destination=outbox_destination,
    )
