"""Exact-approved synthetic submission and evidence reconciliation. No external transport."""

from contextlib import ExitStack
from datetime import UTC, datetime
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from app.applications.domain import Owner, digest
from app.applications.preparation import Package
from app.applications.service import Command, Receipt, execute
from app.browser.control import control, isolated
from app.browser.local import BrowserBlocked
from app.browser.mock_portal import MockPortal
from app.browser.mock_store import read_receipt
from app.browser.worker import AUDIT, MANUAL_GATES, effect_guard, get_job, need, validate_claim
from app.matching.schemas import StrictModel
from app.models import Application, ApplicationAttempt, QueueInbox, QueueOutbox


class MockApproval(StrictModel):
    action: Literal["local_mock_submit"]
    application_id: str
    package_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    preview_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    portal: Literal["greenhouse", "lever", "ashby", "ethereal_local"]
    max_submissions: Literal[1] = 1
    simulated: Literal[True] = True
    expires_at: datetime


def validate_approval(request, now):
    a = MockApproval.model_validate(request["mock_approval"])
    p = request["preview"]
    need(
        a.expires_at.tzinfo is not None
        and now < a.expires_at <= datetime.fromisoformat(p["package"]["expires_at"])
        and a.application_id == request["application_id"]
        and a.package_hash == request["package_hash"]
        and a.preview_hash == request["preview_hash"]
        and a.portal == p["portal"],
        "mock_submission_approval_invalid",
    )
    return a


def begin_dispatch(sessions, work, *, final_preview=None):
    # Persist the point of possible submission before clicking; no retry after this point.
    with effect_guard(sessions, work["job_id"], work["token"]):
        pass
    with sessions.begin() as s:
        c = control(s)
        row = get_job(s, work["job_id"])
        now = datetime.now(UTC)
        need(not c.stopped and c.generation == row.payload["control_generation"], "browser_stopped")
        need(
            row.payload["state"] == "running" and row.payload["worker_token"] == work["token"],
            "browser_worker_fenced",
        )
        validate_claim(s, row, now)
        need(datetime.fromisoformat(row.payload["deadline"]) > now, "browser_execution_timeout")
        need(row.payload.get("submission_started_at") is None, "mock_dispatch_already_started")
        row.payload = {**row.payload, "submission_started_at": now.isoformat()}
        if final_preview is not None:
            need(
                final_preview["sha256"]
                == digest({k: v for k, v in final_preview.items() if k != "sha256"}),
                "final_preview_integrity",
            )
            row.payload = {**row.payload, "final_preview": final_preview}


def binding(work, attempt_id):
    r = work["request"]
    return {
        "application_id": r["application_id"],
        "attempt_id": attempt_id,
        "package_hash": r["package_hash"],
        "preview_hash": r["preview_hash"],
        "resume_sha256": r["preview"]["resume_sha256"],
        "portal": r["preview"]["portal"],
    }


def verify_evidence(session, row, evidence, now):
    need(isinstance(evidence, dict), "mock_receipt_required")
    req = row.payload["request"]
    need(digest(req) == row.payload["request_hash"], "browser_job_modified")
    expected = binding({"request": req}, row.payload["attempt_id"])
    need(all(evidence.get(k) == v for k, v in expected.items()), "mock_receipt_binding_mismatch")
    need(
        evidence.get("simulated") is True
        and evidence.get("provider") == "local_mock_portal"
        and evidence.get("outcome") in {"accepted", "rejected", "validation_failure"}
        and evidence.get("artifact_sha256")
        == digest({k: v for k, v in evidence.items() if k != "artifact_sha256"}),
        "mock_receipt_integrity_invalid",
    )
    need(
        read_receipt(session, row.payload["attempt_id"]) == evidence,
        "mock_receipt_not_in_provider_ledger",
    )
    captured = datetime.fromisoformat(evidence["captured_at"])
    need(
        row.payload.get("submission_started_at") is not None
        and captured.tzinfo is not None
        and datetime.fromisoformat(row.payload["submission_started_at"]) <= captured <= now,
        "mock_receipt_time_invalid",
    )
    validate_approval(req, datetime.fromisoformat(row.payload["submission_started_at"]))
    return Receipt(
        application_id=row.application_id,
        attempt_id=row.payload["attempt_id"],
        kind="employer_receipt" if evidence["outcome"] == "accepted" else "verified_not_submitted",
        reference="sandbox://evidence/" + evidence["receipt_id"],
        receipt_id=evidence["receipt_id"],
        artifact_sha256=evidence["artifact_sha256"],
        captured_at=captured,
        verified=True,
        simulated=True,
    )


def result_outbox(session, row, result, version, suffix):
    session.add(
        QueueOutbox(
            id=row.id + suffix,
            application_id=row.application_id,
            version=version,
            payload={"_destination": "browser.result", **result},
            delivered=False,
            attempts=0,
        )
    )


def complete(sessions, work, kind, *, evidence=None, reason="mock_execution_result"):
    allowed = {
        "confirmed",
        "rejected",
        "validation_failure",
        "not_attempted",
        "manual_required",
        "uncertain",
    }
    need(kind in allowed, "invalid_mock_result")
    now = datetime.now(UTC)
    fingerprint = digest({"kind": kind, "evidence": evidence, "reason": reason})
    with sessions.begin() as s:
        control(s)  # STOP prohibits actions, not recording already-observed evidence.
        row = get_job(s, work["job_id"])
        need(row.payload["worker_token"] == work["token"], "browser_worker_fenced")
        if row.delivered:
            need(row.payload.get("result_hash") == fingerprint, "browser_result_replay_conflict")
            return row.payload["result"]
        app = s.scalar(
            select(Application).where(Application.id == row.application_id).with_for_update()
        )
        need(
            row.payload["state"] == "running"
            and app.status == "processing"
            and app.version == row.version,
            "browser_claim_state_changed",
        )
        receipt = verify_evidence(s, row, evidence, now) if evidence else None
        if kind in {"confirmed", "rejected"}:
            need(
                receipt is not None
                and evidence["outcome"] == ("accepted" if kind == "confirmed" else "rejected"),
                "mock_receipt_required",
            )
        if kind == "validation_failure" and receipt:
            need(evidence["outcome"] == "validation_failure", "mock_receipt_binding_mismatch")
        attempted = row.payload.get("submission_started_at") is not None
        known_negative = (
            kind in {"not_attempted", "manual_required", "validation_failure"} and not attempted
        )
        known_negative |= receipt is not None and evidence["outcome"] in {
            "rejected",
            "validation_failure",
        }
        outcome = (
            "submitted"
            if kind == "confirmed"
            else (
                "blocked"
                if known_negative and kind in {"manual_required", "not_attempted"}
                else "failed"
                if known_negative
                else "uncertain"
            )
        )
        state = execute(
            s,
            app.id,
            Command(
                event_id=row.id + ":mock-result",
                expected_version=app.version,
                actor=Owner.CAREERPILOT,
                action="result",
                attempt_id=row.payload["attempt_id"],
                outcome=outcome,
                confirmed_no_submission=known_negative,
                evidence=receipt,
                reason=reason,
            ),
            now,
            outbox_destination=AUDIT,
        )
        saved = {
            "kind": "uncertain" if state["status"] == "needs_verification" else kind,
            "application_id": app.id,
            "attempt_id": row.payload["attempt_id"],
            "package_hash": row.payload["request"]["package_hash"],
            "application_status": state["status"],
            "simulated": True,
            "evidence_class": "synthetic_mock_submission",
            "evidence": evidence,
            "submission_intent_recorded": attempted,
            "reason": reason,
            "recorded_at": now.isoformat(),
        }
        if row.payload.get("final_preview") is not None:
            saved["final_preview"] = row.payload["final_preview"]
        row.payload = {
            **row.payload,
            "result": saved,
            "result_hash": fingerprint,
            "state": "uncertain" if saved["kind"] == "uncertain" else "complete",
        }
        row.delivered = True
        result_outbox(s, row, saved, state["version"], ":publication")
        return saved


def run_work(sessions, work):
    with sessions() as s:
        isolated(s)
        attempt_id = get_job(s, work["job_id"]).payload["attempt_id"]
    guard = lambda: effect_guard(sessions, work["job_id"], work["token"])  # noqa: E731
    intent = False
    portal_type = MockPortal
    if work["request"]["preview"]["portal"] == "ethereal_local":
        from app.browser.independent import AttendedPortal

        portal_type = AttendedPortal
    try:
        with ExitStack() as stack:
            with guard():
                browser = stack.enter_context(
                    portal_type(sessions, work, binding(work, attempt_id))
                )
            req = work["request"]
            schema = browser.schema()
            known = {a["key"] for a in req["preview"]["package"]["answers"]} | {"resume"}
            if portal_type is not MockPortal:
                known |= {"consent", "website", "portfolio"}
            if any(f["key"] not in known for f in schema["fields"]):
                raise BrowserBlocked("unresolved_form_questions")
            if req.get("campaign_authority") is not None:
                from app.browser.fixtures import resume_bytes
                from app.browser.general import GeneralForm, label_key

                p = req["preview"]["package"]
                engine = GeneralForm(
                    browser.page,
                    {a["key"]: a["text"] for a in p["answers"]},
                    guard=guard,
                    adapter={
                        label_key(f["label"]): f["key"]
                        for f in schema["fields"]
                        if f["type"] != "file"
                    },
                    submit_label="Submit application (disabled by policy)",
                )
                preview = engine.fill(
                    asset={
                        "name": f"synthetic-{p['resume']['family']}.pdf",
                        "mimeType": "application/pdf",
                        "buffer": resume_bytes(p["resume"]["family"]),
                    },
                    expected_asset_hash=p["resume"]["sha256"],
                )
                validation = {"invalid_fields": [], "blockers": [], "general_preview": preview}
            else:
                validation = browser.fill_preview(
                    req["preview"], req["preview_hash"], effect_guard=guard
                )
            if validation["invalid_fields"] or validation["blockers"]:
                raise BrowserBlocked("mock_validation_failure")
            browser.final_validation()
            if portal_type is MockPortal:
                begin_dispatch(sessions, work)
            else:
                begin_dispatch(sessions, work, final_preview=browser.capture_final_preview())
            intent = True
            # STOP and approval/owner/lease/version/reservation checks immediately precede click.
            with guard():
                evidence = browser.click_once()
        kind = {
            "accepted": "confirmed",
            "rejected": "rejected",
            "validation_failure": "validation_failure",
        }[evidence["outcome"]]
    except BrowserBlocked as exc:
        reason = str(exc)
        kind = (
            "uncertain"
            if intent
            else ("manual_required" if reason in MANUAL_GATES else "validation_failure")
        )
        return complete(
            sessions,
            work,
            kind,
            reason="mock_manual_required"
            if kind == "manual_required"
            else "mock_validation_failed"
            if not intent
            else "mock_execution_uncertain",
        )
    except Exception:
        return complete(
            sessions,
            work,
            "uncertain" if intent else "not_attempted",
            reason="mock_execution_uncertain" if intent else "mock_not_attempted",
        )
    return complete(sessions, work, kind, evidence=evidence)


def reconcile(sessions, job_id, *, actor, expected_version):
    need(actor == Owner.MANUAL, "manual_reconciliation_required")
    with sessions.begin() as s:
        control(s)
        row = get_job(s, job_id)
        app = s.scalar(
            select(Application).where(Application.id == row.application_id).with_for_update()
        )
        if row.payload.get("reconciliation"):
            need(
                row.payload["reconciliation"]["expected_version"] == expected_version,
                "reconciliation_version_conflict",
            )
            return row.payload["reconciliation"]["result"]
        need(
            app.status == "needs_verification" and app.version == expected_version,
            "manual_reconciliation_state_required",
        )
        evidence = read_receipt(s, row.payload["attempt_id"])
        receipt = verify_evidence(s, row, evidence, datetime.now(UTC))
        attempt = s.get(ApplicationAttempt, row.payload["attempt_id"])
        package = Package.model_validate(app.package)
        need(
            app.owner == attempt.owner == Owner.CAREERPILOT
            and app.approved_hash
            == attempt.package_hash
            == evidence["package_hash"]
            == package.content_hash()
            == package.package_hash,
            "mock_receipt_binding_mismatch",
        )
        state = execute(
            s,
            app.id,
            Command(
                event_id=job_id + ":mock-reconcile",
                expected_version=expected_version,
                actor=Owner.MANUAL,
                action="resolve",
                attempt_id=attempt.id,
                outcome="submitted" if evidence["outcome"] == "accepted" else "failed",
                evidence=receipt,
            ),
            outbox_destination=AUDIT,
        )
        result = {
            "kind": "confirmed" if evidence["outcome"] == "accepted" else evidence["outcome"],
            "application_status": state["status"],
            "simulated": True,
            "evidence": evidence,
            "evidence_class": "synthetic_mock_submission",
            "reconciled_by": "manual",
        }
        row.payload = {
            **row.payload,
            "reconciliation": {"expected_version": expected_version, "result": result},
        }
        result_outbox(s, row, result, state["version"], ":reconciled-publication")
        return result


def accept_publication(sessions, event_id, payload):
    """Durable local mock consumer; never Sheets, Gmail, notifications or an HTTP service."""
    with sessions.begin() as s:
        isolated(s)
        key = "mockpub:" + event_id
        old = s.get(QueueInbox, key)
        fingerprint = digest(payload)
        if old:
            need(old.fingerprint == fingerprint, "mock_publication_conflict")
        else:
            s.add(
                QueueInbox(
                    event_id=key,
                    fingerprint=fingerprint,
                    outcome="applied",
                    received_at=datetime.now(UTC),
                )
            )


def publish(sessions):
    count = 0
    with sessions.begin() as s:
        isolated(s)
        rows = s.scalars(
            select(QueueOutbox)
            .where(
                QueueOutbox.payload["_destination"].as_string() == "browser.result",
                QueueOutbox.delivered.is_(False),
            )
            .order_by(QueueOutbox.application_id, QueueOutbox.version)
            .with_for_update(skip_locked=True)
        )
        for row in rows:
            row.attempts += 1
            try:
                accept_publication(sessions, row.id, row.payload)
            except Exception:
                row.error_code = "mock_publication_uncertain"
                break
            row.delivered = True
            row.error_code = None
            count += 1
    return count
