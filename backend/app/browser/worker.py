"""One-shot local preview worker backed by the existing application/outbox/budget ledger.

There is no submission transport. Dispatch uncertainty is retained for manual review;
synthetic preview artifacts are never promoted to employer receipt evidence.
"""

import hashlib
import re
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.applications.budgets import bound_budget
from app.applications.domain import ApplicationError, Owner, Status, canonical_url, digest
from app.applications.preparation import Package
from app.applications.service import Command, execute
from app.browser.control import control
from app.browser.fixtures import GATES, PORTALS, resume_bytes
from app.browser.local import BrowserBlocked, LocalBrowser
from app.models import Application, ApplicationAttempt, BudgetReservation, QueueOutbox

DESTINATION = "browser.preview"
AUDIT = "browser.audit"
MANUAL_GATES = {
    "captcha_manual_required",
    "otp_manual_required",
    "authentication_manual_required",
    "unsupported_embedded_portal",
    "assessment_candidate_required",
    "unresolved_form_questions",
    "form_changed_since_preview",
    "form_changed_during_fill",
}


def need(condition, code):
    if not condition:
        raise ApplicationError(code)


def job_query():
    return select(QueueOutbox).where(QueueOutbox.payload["_destination"].as_string() == DESTINATION)


def get_job(session, job_id):
    row = session.scalar(job_query().where(QueueOutbox.id == job_id).with_for_update())
    need(row is not None, "browser_job_not_found")
    return row


def validate_package(app, package_hash, now):
    need(app.mode == "sandbox" and app.candidate_ref.startswith("sandbox-"), "synthetic_only")
    canonical_url(app.application_url)
    need(app.owner == Owner.CAREERPILOT, "owner_mismatch")
    need(app.package is not None, "approved_package_required")
    p = Package.model_validate(app.package)
    need(
        p.package_hash == p.content_hash() == app.approved_hash == package_hash
        and p.expires_at > now
        and p.created_at <= now
        and not p.blockers
        and p.eligibility == "eligible"
        and (p.candidate_ref, p.campaign_ref, p.job_ref)
        == (app.candidate_ref, app.campaign_ref, app.job_key),
        "approved_package_required",
    )
    need(p.resume is not None and p.resume.approved, "synthetic_asset_required")
    need(
        hashlib.sha256(resume_bytes(p.resume.family)).hexdigest() == p.resume.sha256,
        "synthetic_asset_required",
    )
    return p


def enqueue(
    session,
    application_id,
    expected_version,
    package_hash,
    preview,
    preview_hash,
    job_id,
    *,
    gate="none",
    manual=False,
    mock_approval=None,
    attended_approval=None,
    campaign_authority=None,
    now=None,
):
    """Exact preview approval is supplied by the local test caller, never by a portal.

    Claim + shared reservation + outbox intent commit together. No separate browser
    ownership or lease ledger is created. The existing attempt is the sole claim.
    """
    now = now or datetime.now(UTC)
    c = control(session)
    need(not c.stopped, "browser_stopped")
    need(bool(re.fullmatch(r"browser:[a-zA-Z0-9_-]{1,50}", job_id)), "invalid_browser_job_id")
    need(
        preview.get("portal") in (PORTALS | {"ethereal_local"})
        and gate in GATES
        and type(manual) is bool,
        "unsupported_local_fixture",
    )
    request = {
        "application_id": application_id,
        "expected_version": expected_version,
        "package_hash": package_hash,
        "preview": preview,
        "preview_hash": preview_hash,
        "gate": gate,
        "manual": manual,
        "mock_approval": mock_approval,
    }
    if attended_approval is not None or preview.get("portal") == "ethereal_local":
        request["attended_approval"] = attended_approval
    if campaign_authority is not None:
        request["campaign_authority"] = campaign_authority
    fingerprint = digest(request)
    old = session.get(QueueOutbox, job_id)
    if old:
        need(old.payload.get("request_hash") == fingerprint, "idempotency_key_reused")
        return old.payload
    if "attended_approval" in request:
        from app.browser.independent import validate_attended

        validate_attended(session, request, now, reserving=True)
    app = session.scalar(
        select(Application).where(Application.id == application_id).with_for_update()
    )
    need(app is not None, "application_not_found")
    need(app.version == expected_version, "stale_version")
    need(app.status == Status.APPROVED, "approved_application_required")
    p = validate_package(app, package_hash, now)
    if campaign_authority is not None:
        from app.campaigns.runner import validate_bound

        validate_bound(session, app, campaign_authority, now)
    if mock_approval is not None:
        from app.browser.submission import validate_approval

        validate_approval(request, now)
    need(bound_budget(session, app.campaign_ref) is not None, "browser_shared_budget_required")
    need(
        preview.get("preview_sha256")
        == preview_hash
        == digest({k: v for k, v in preview.items() if k != "preview_sha256"})
        and preview.get("package") == p.model_dump(mode="json")
        and preview.get("resume_sha256") == p.resume.sha256
        and preview.get("schema_sha256") == digest(preview.get("schema"))
        and preview.get("mode") == "local_mock_preview"
        and preview.get("submission_authorized") is False,
        "browser_preview_approval_mismatch",
    )
    claimed = execute(
        session,
        application_id,
        Command(
            event_id=job_id + ":claim",
            expected_version=expected_version,
            actor=Owner.CAREERPILOT,
            action="claim",
            package_hash=package_hash,
        ),
        now,
        outbox_destination=AUDIT,
    )
    payload = {
        "_destination": DESTINATION,
        "request_hash": fingerprint,
        "request": request,
        "state": "queued",
        "attempt_id": claimed["attempt_id"],
        "control_generation": c.generation,
        "worker_token": None,
        "created_at": now.isoformat(),
        "result": None,
    }
    session.add(
        QueueOutbox(
            id=job_id,
            application_id=application_id,
            version=claimed["version"],
            payload=payload,
            delivered=False,
            attempts=0,
        )
    )
    session.flush()
    return payload


def validate_claim(session, row, now):
    app = session.scalar(
        select(Application).where(Application.id == row.application_id).with_for_update()
    )
    need(
        app is not None and app.status == Status.PROCESSING and app.version == row.version,
        "browser_claim_state_changed",
    )
    attempt = session.get(ApplicationAttempt, row.payload["attempt_id"])
    need(
        attempt is not None
        and attempt.application_id == app.id
        and attempt.owner == Owner.CAREERPILOT
        and attempt.status == "processing",
        "browser_attempt_mismatch",
    )
    request = row.payload["request"]
    need(digest(request) == row.payload["request_hash"], "browser_job_modified")
    need(attempt.package_hash == request["package_hash"], "browser_attempt_mismatch")
    validate_package(app, request["package_hash"], now)
    if request.get("campaign_authority") is not None:
        from app.campaigns.runner import validate_bound

        validate_bound(session, app, request["campaign_authority"], now)
    if (
        request.get("attended_approval") is not None
        or request["preview"]["portal"] == "ethereal_local"
    ):
        from app.browser.independent import validate_attended

        validate_attended(session, request, now, reserving=False)
    if request.get("mock_approval") is not None:
        from app.browser.submission import validate_approval

        validate_approval(request, now)
    budget = bound_budget(session, app.campaign_ref)
    held = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.budget_id == budget,
            BudgetReservation.kind == "submission",
            BudgetReservation.work_key == app.id + ":" + attempt.id,
        )
    )
    need(
        budget is not None
        and held is not None
        and held.status == "pending"
        and held.owner == Owner.CAREERPILOT,
        "browser_reservation_not_held",
    )
    need(attempt.lease_until > now, "browser_lease_expired")
    return attempt


def start(sessions, job_id=None, *, now=None, mock_allowed=True):
    now = now or datetime.now(UTC)
    with sessions.begin() as s:
        c = control(s)
        need(not c.stopped, "browser_stopped")
        query = job_query().where(
            QueueOutbox.delivered.is_(False), QueueOutbox.payload["state"].as_string() == "queued"
        )
        if job_id:
            query = query.where(QueueOutbox.id == job_id)
        if not mock_allowed:
            query = query.where(
                QueueOutbox.payload["request"]["mock_approval"].as_string().is_(None)
            )
        row = s.scalar(query.order_by(QueueOutbox.id).with_for_update(skip_locked=True).limit(1))
        if row is None:
            return None
        need(row.payload["control_generation"] == c.generation, "browser_control_fenced")
        attempt = validate_claim(s, row, now)
        token = str(uuid4())
        row.payload = {
            **row.payload,
            "state": "running",
            "worker_token": token,
            "started_at": now.isoformat(),
            "deadline": min(attempt.lease_until, now + timedelta(seconds=60)).isoformat(),
        }
        row.attempts += 1
        return {"job_id": row.id, "token": token, "request": row.payload["request"]}


@contextmanager
def effect_guard(sessions, job_id, token):
    """Serialize STOP with each bounded local mutation, not with an entire browser run.

    Once STOP returns, no further guarded action can begin. An already-running bounded
    local action may complete before STOP acquires the control lock. No real transport.
    """
    with sessions.begin() as s:
        c = control(s)
        need(not c.stopped, "browser_stopped")
        row = get_job(s, job_id)
        need(
            row.payload["state"] == "running" and row.payload["worker_token"] == token,
            "browser_worker_fenced",
        )
        need(row.payload["control_generation"] == c.generation, "browser_control_fenced")
        now = datetime.now(UTC)
        validate_claim(s, row, now)
        need(datetime.fromisoformat(row.payload["deadline"]) > now, "browser_execution_timeout")
        yield


def finish(sessions, job_id, token, result, *, now=None):
    """Persist a terminal preview or uncertainty in the same transaction as reconciliation."""
    now = now or datetime.now(UTC)
    with sessions.begin() as s:
        c = control(s)  # Reconciliation remains possible while stopped.
        row = get_job(s, job_id)
        need(row.payload["request"].get("mock_approval") is None, "mock_result_handler_required")
        need(row.payload["worker_token"] == token, "browser_worker_fenced")
        fingerprint = digest(result)
        if row.delivered:
            need(row.payload.get("result_hash") == fingerprint, "browser_result_replay_conflict")
            return row.payload["result"]
        need(row.payload["state"] == "running", "browser_worker_fenced")
        app = s.scalar(
            select(Application).where(Application.id == row.application_id).with_for_update()
        )
        attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
        need(
            app.version == row.version
            and app.status == Status.PROCESSING
            and attempt.status == "processing",
            "browser_claim_state_changed",
        )
        safe = result.get("kind") in {"preview_complete", "manual_required"}
        need(
            result.get("kind") in {"preview_complete", "manual_required", "uncertain"},
            "invalid_browser_result",
        )
        need(set(result) <= {"kind", "reason", "preview", "validation"}, "invalid_browser_result")
        reason = result.get("reason", "browser_execution_uncertain")
        allowed = MANUAL_GATES | {"local_preview_complete", "browser_execution_uncertain"}
        need(reason in allowed, "invalid_browser_result")
        if safe:
            if result["kind"] == "preview_complete":
                need(
                    result.get("preview") == row.payload["request"]["preview"],
                    "browser_result_preview_mismatch",
                )
                validation = result.get("validation", {})
                need(
                    validation.get("submission_attempts") == 0
                    and validation.get("ready_for_live_submission") is False
                    and validation.get("upload_verified") is True
                    and not validation.get("invalid_fields")
                    and not validation.get("blockers"),
                    "invalid_browser_result",
                )
            else:
                need(reason in MANUAL_GATES, "invalid_browser_result")
            # Any loss of fencing or approval at acknowledgement conservatively retains capacity.
            try:
                validate_claim(s, row, now)
            except (ApplicationError, ValueError):
                safe = False
        if (
            c.stopped
            or c.generation != row.payload["control_generation"]
            or datetime.fromisoformat(row.payload["deadline"]) <= now
            or attempt.lease_until <= now
        ):
            safe = False
        outcome = "blocked" if safe else "uncertain"
        state = execute(
            s,
            app.id,
            Command(
                event_id=job_id + ":result",
                expected_version=app.version,
                actor=Owner.CAREERPILOT,
                action="result",
                attempt_id=attempt.id,
                outcome=outcome,
                confirmed_no_submission=safe,
                reason=reason if safe else "browser_execution_uncertain",
            ),
            now,
            outbox_destination=AUDIT,
        )
        saved = {
            **result,
            "kind": result["kind"] if safe else "uncertain",
            "application_status": state["status"],
            "evidence_class": "synthetic_preview_only",
            "employer_evidence": None,
            "submission_attempts": 0,
        }
        row.payload = {
            **row.payload,
            "state": "complete" if safe else "uncertain",
            "result": saved,
            "result_hash": fingerprint,
            "finished_at": now.isoformat(),
        }
        row.delivered = True
        return saved


def recover(sessions, *, now=None):
    """Fence expired queued/running work. Never requeue or replay a browser action."""
    now = now or datetime.now(UTC)
    count = 0
    with sessions.begin() as s:
        control(s)
        for row in s.scalars(job_query().where(QueueOutbox.delivered.is_(False)).with_for_update()):
            app = s.scalar(
                select(Application).where(Application.id == row.application_id).with_for_update()
            )
            attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
            deadline = row.payload.get("deadline", attempt.lease_until.isoformat())
            if attempt.lease_until > now and datetime.fromisoformat(deadline) > now:
                continue
            need(
                app.version == row.version and app.status == Status.PROCESSING,
                "browser_recovery_state_conflict",
            )
            state = execute(
                s,
                app.id,
                Command(
                    event_id=row.id + ":recovery",
                    expected_version=app.version,
                    actor=Owner.CAREERPILOT,
                    action="expire" if attempt.lease_until <= now else "result",
                    attempt_id=attempt.id,
                    outcome="uncertain",
                    reason="browser_execution_uncertain",
                ),
                now,
                outbox_destination=AUDIT,
            )
            row.payload = {
                **row.payload,
                "state": "uncertain",
                "worker_token": None,
                "result": {
                    "kind": "uncertain",
                    "application_status": state["status"],
                    "evidence_class": "synthetic_mock_submission"
                    if row.payload["request"].get("mock_approval")
                    else "synthetic_preview_only",
                    "employer_evidence": None,
                    "simulated": True,
                },
            }
            if row.payload["request"].get("mock_approval"):
                from app.browser.submission import result_outbox

                result_outbox(
                    s, row, row.payload["result"], state["version"], ":recovery-publication"
                )
            row.delivered = True
            count += 1
    return count


def run_once(sessions, job_id=None, *, mock_allowed=True):
    work = start(sessions, job_id, mock_allowed=mock_allowed)
    if work is None:
        return None
    if work["request"].get("mock_approval") is not None:
        from app.browser.submission import run_work

        return run_work(sessions, work)
    job_id, token, req = work["job_id"], work["token"], work["request"]
    guard = lambda: effect_guard(sessions, job_id, token)  # noqa: E731
    try:
        with ExitStack() as stack:
            with guard():
                browser = stack.enter_context(
                    LocalBrowser(req["preview"]["portal"], gate=req["gate"], manual=req["manual"])
                )
            schema = browser.schema()
            # New required declarations/unknown questions are never auto-answered.
            known = {a["key"] for a in req["preview"]["package"]["answers"]} | {"resume"}
            if any(f["key"] not in known for f in schema["fields"]):
                raise BrowserBlocked("unresolved_form_questions")
            validation = browser.fill_preview(
                req["preview"], req["preview_hash"], effect_guard=guard
            )
            if validation["invalid_fields"] or validation["blockers"]:
                raise BrowserBlocked("unresolved_form_questions")
            result = {
                "kind": "preview_complete",
                "reason": "local_preview_complete",
                "preview": req["preview"],
                "validation": validation,
            }
    except BrowserBlocked as exc:
        reason = str(exc)
        result = (
            {"kind": "manual_required", "reason": reason}
            if reason in MANUAL_GATES
            else {"kind": "uncertain", "reason": "browser_execution_uncertain"}
        )
    except Exception:
        # Provider exceptions may contain page/credential text. Persist only this safe code.
        result = {"kind": "uncertain", "reason": "browser_execution_uncertain"}
    # BaseException/process death deliberately leaves the committed dispatch for recover().
    return finish(sessions, job_id, token, result)


def status(sessions):
    with sessions.begin() as s:
        c = control(s)
        return {
            "mode": "local_test_only",
            "stopped": c.stopped,
            "generation": c.generation,
            "jobs": [
                {"id": r.id, "state": r.payload["state"], "dispatches": r.attempts}
                for r in s.scalars(job_query())
            ],
            "real_submission_enabled": False,
        }
