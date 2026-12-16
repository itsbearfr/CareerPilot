"""Human-assisted records in the canonical application ledger; no external transport."""

from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.applications.budgets import usage
from app.applications.domain import ApplicationError, digest
from app.applications.planning_budget import ledger
from app.matching.discovery_review import canonical_url
from app.models import (
    Application,
    ApplicationHistory,
    BudgetReservation,
    QueueOutbox,
)


def safe_url(url):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.username or p.password or len(url) > 2048:
        raise ApplicationError("official_https_url_required")
    return canonical_url(url).split("#")[0]


def audit(session, app, action, event_id, fingerprint, before, details, *, actor="manual"):
    now = datetime.now(UTC)
    result = {
        "application_id": app.id,
        "status": app.status,
        "version": app.version,
        "details": details,
        "external_action": False,
    }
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
    session.add(
        QueueOutbox(
            id=event_id,
            application_id=app.id,
            version=app.version,
            payload={"destination": "product_audit", "kind": "assisted_record", **result},
            delivered=False,
            attempts=0,
        )
    )
    session.flush()
    return result


def replay(session, event_id, fingerprint):
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "assisted:" + event_id},
    )
    old = session.get(ApplicationHistory, event_id)
    if old:
        if old.fingerprint != fingerprint:
            raise ApplicationError("event_identity_conflict")
        return old.result


def prepare(session, package, event_id, candidate_ref="local-approved-profile", *, actor="manual"):
    if actor not in {"manual", "careerpilot"}:
        raise ApplicationError("invalid_preparation_actor")
    fingerprint = digest({"prepare": package})
    if old := replay(session, event_id, fingerprint):
        return old
    url = safe_url(package["url"])
    if package.get("kind") not in {"real_opportunity_local_preparation", "synthetic_demo"}:
        raise ApplicationError("review_package_required")
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "application-candidate:" + candidate_ref},
    )
    old = session.scalar(
        select(Application).where(
            Application.candidate_ref == candidate_ref, Application.url_hash == digest(url)
        )
    )
    if old:
        if old.mode != "assisted":
            raise ApplicationError("existing_execution_hold")
        if old.package.get("package_hash") != package.get("package_hash"):
            if old.status != "prepared":
                raise ApplicationError("attempted_package_immutable")
            old.package = deepcopy(package)
            old.approved_hash = None
            old.version += 1
            old.updated_at = datetime.now(UTC)
            return audit(
                session,
                old,
                "assisted_package_review",
                event_id,
                fingerprint,
                "prepared",
                {"approvals_invalidated": True},
                actor=actor,
            )
        return {
            "application_id": old.id,
            "status": old.status,
            "version": old.version,
            "already_recorded": True,
        }
    now = datetime.now(UTC)
    app = Application(
        id=str(uuid4()),
        candidate_ref=candidate_ref,
        campaign_ref=package["track"],
        job_key=package["job_key"],
        company=package["company"],
        title=package["title"],
        application_url=url,
        url_hash=digest(url),
        mode="assisted",
        owner="careerpilot",
        status="prepared",
        version=1,
        package=deepcopy(package),
        blockers=package.get("blockers", []),
        next_action="review_prepared_answers_and_required_consent",
        created_at=now,
        updated_at=now,
    )
    session.add(app)
    session.flush()
    return audit(
        session,
        app,
        "assisted_prepare",
        event_id,
        fingerprint,
        None,
        {"route": "human_assisted", "simulated": package["kind"] == "synthetic_demo"},
        actor=actor,
    )


def record(
    session,
    app_id,
    version,
    event_id,
    outcome,
    reference,
    note,
    *,
    receipt_confirmed=False,
    happened_at=None,
):
    """Record the user's report. A claim is not provider-verified evidence or a send permission."""
    if outcome not in {
        "uncertain",
        "submitted",
        "not_submitted",
        "assessment",
        "interview",
        "rejected",
        "offer",
    }:
        raise ApplicationError("invalid_report_outcome")
    if len(note) > 4000 or not note.strip():
        raise ApplicationError("bounded_evidence_note_required")
    if reference:
        safe_url(reference)
    if outcome == "submitted" and (not reference or not receipt_confirmed):
        raise ApplicationError("employer_receipt_and_human_confirmation_required")
    if outcome == "not_submitted" and (not reference or not receipt_confirmed):
        raise ApplicationError("verified_non_submission_evidence_required")
    now = datetime.now(UTC)
    supplied_time = happened_at
    happened_at = happened_at or now
    if happened_at.tzinfo is None or happened_at > now:
        raise ApplicationError("valid_past_evidence_timestamp_required")
    details = {
        "outcome": outcome,
        "reference": reference,
        "note": note,
        "human_verified_receipt": receipt_confirmed,
        "provider_verified": False,
        "happened_at": happened_at.isoformat(),
        "source": "user_reported",
    }
    fingerprint = digest(
        {
            "id": app_id,
            "version": version,
            **details,
            "happened_at": supplied_time.isoformat() if supplied_time else None,
        }
    )
    if old := replay(session, event_id, fingerprint):
        return old
    app = session.scalar(select(Application).where(Application.id == app_id).with_for_update())
    if app is None or app.mode != "assisted":
        raise ApplicationError("assisted_record_required")
    if app.version != version:
        raise ApplicationError("stale_version")
    campaign_job = session.scalar(
        select(QueueOutbox).where(
            QueueOutbox.application_id == app.id,
            QueueOutbox.payload["_destination"].as_string() == "campaign.browser",
        )
    )
    if campaign_job and outcome in {"submitted", "uncertain", "not_submitted"}:
        from app.campaigns.execution import reconcile

        # Resolve the original attempt/reservation, never add a manual shadow slot.
        return reconcile(
            session, campaign_job.id, event_id, outcome, details, request_fingerprint=fingerprint
        )
    if app.status in {"submitted", "assessment", "interview", "rejected", "offer"} and outcome in {
        "submitted",
        "uncertain",
        "not_submitted",
    }:
        raise ApplicationError("duplicate_or_conflicting_submission_report")
    if outcome in {"assessment", "interview", "rejected", "offer"} and app.status not in {
        "submitted",
        "assessment",
        "interview",
    }:
        raise ApplicationError("submission_record_required")
    before = app.status
    # Retrospective reports must never be discarded merely because they exceed a limit.
    # Count them in canonical reservations without treating this record as prior permission.
    budget = ledger(session)
    reservation = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.budget_id == budget,
            BudgetReservation.kind == "submission",
            BudgetReservation.work_key == "assisted:" + app.id,
        )
    )
    if outcome in {"uncertain", "submitted", "not_submitted"}:
        status = {"uncertain": "uncertain", "submitted": "confirmed", "not_submitted": "released"}[
            outcome
        ]
        local_day = happened_at.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        event = {
            "status": status,
            "at": now.isoformat(),
            "source": "user_reported",
            "evidence": reference,
            "simulated": app.package.get("kind") == "synthetic_demo",
            "prior_execution_authorization_implied": False,
        }
        if reservation is None:
            reservation = BudgetReservation(
                id=str(uuid4()),
                budget_id=budget,
                kind="submission",
                work_key="assisted:" + app.id,
                owner="careerpilot",
                local_day=local_day,
                status=status,
                created_at=now,
                history=[event],
            )
            session.add(reservation)
        else:
            reservation.status = status
            reservation.history = [*reservation.history, event]
        reservation.resolved_day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        session.flush()
        details["reservation_id"] = reservation.id
        details["reported_budget_exceeded"] = usage(session, budget, "submission", local_day) > 30
    app.status = {"uncertain": "needs_verification", "not_submitted": "failed"}.get(
        outcome, outcome
    )
    app.version += 1
    app.updated_at = now
    app.next_action = (
        "manual_reconciliation_no_retry"
        if outcome == "uncertain"
        else "new_exact_approval_required"
        if outcome == "not_submitted"
        else "monitor_response"
    )
    if outcome == "submitted":
        app.submitted_at = happened_at
    details["simulated"] = app.package.get("kind") == "synthetic_demo"
    return audit(session, app, "assisted_report", event_id, fingerprint, before, details)


def accept_review(session, app_id, version, event_id):
    app = session.scalar(select(Application).where(Application.id == app_id).with_for_update())
    if not app or app.mode != "assisted" or app.status != "prepared" or app.version != version:
        raise ApplicationError("current_prepared_package_required")
    if any(a.get("requires_confirmation") for a in app.package.get("answers", [])):
        raise ApplicationError("required_answers_unconfirmed")
    content = {k: v for k, v in app.package.items() if k != "package_hash"}
    if digest(content) != app.package.get("package_hash"):
        raise ApplicationError("package_integrity_changed")
    app.approved_hash = app.package["package_hash"]
    app.version += 1
    app.updated_at = datetime.now(UTC)
    return audit(
        session,
        app,
        "assisted_review",
        event_id,
        digest({"review": content}),
        "prepared",
        {"review_only": True, "submission_authorized": False},
    )


def records(session):
    output = []
    for app in session.scalars(
        select(Application)
        .where(Application.mode == "assisted")
        .order_by(Application.updated_at.desc())
    ).all():
        events = session.scalars(
            select(ApplicationHistory)
            .where(ApplicationHistory.application_id == app.id)
            .order_by(ApplicationHistory.occurred_at)
        ).all()
        output.append(
            {
                "id": app.id,
                "version": app.version,
                "company": app.company,
                "title": app.title,
                "url": app.application_url,
                "status": app.status,
                "owner": app.owner,
                "review_accepted": bool(
                    app.approved_hash and app.approved_hash == app.package.get("package_hash")
                ),
                "simulated": app.package.get("kind") == "synthetic_demo",
                "package": app.package,
                "next_action": app.next_action,
                "history": [e.result for e in events],
            }
        )
    return output
