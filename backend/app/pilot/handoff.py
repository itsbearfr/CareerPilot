"""Durable, single-use manual relay. Human attestations are not Bear authentication.

No HTTP, Google credentials, browser, email or employer submission implementation.
All mutating calls require a caller-owned transaction. Do not delete/reset this journal.
"""

import hashlib
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, HttpUrl, model_validator
from sqlalchemy import text

from app.applications.domain import digest
from app.matching.schemas import StrictModel
from app.pilot.models import PilotCase, PilotEvent

SHA = r"^[a-f0-9]{64}$"
CHECKS = {
    "vacancy",
    "paid",
    "no_candidate_fee",
    "education",
    "skills",
    "india_location",
    "dates_duration",
    "weekly_hours",
    "daily_overlap",
    "history",
    "privacy_consent",
}


class PilotError(ValueError):
    """Safe codes only: no personal data or raw input in errors."""


class Check(StrictModel):
    status: Literal["pass", "fail", "unknown"]
    evidence_sha256: str = Field(pattern=SHA)
    explanation: str = Field(min_length=1, max_length=1200)


class Answer(StrictModel):
    field: str = Field(min_length=1, max_length=100)
    value: str | None
    required: bool
    confirmed: bool
    evidence_sha256: str = Field(pattern=SHA)


class Package(StrictModel):
    schema_version: Literal[1] = 1
    eligibility_policy: Literal["strict_v1", "application_policy_v2"] = "strict_v1"
    version: int = Field(ge=1, strict=True)
    candidate_key: str = Field(pattern=SHA)
    company: str = Field(min_length=1, max_length=200)
    job_key: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=300)
    application_url: HttpUrl
    submission_owner: Literal["bear"] = "bear"
    resume_filename: str = Field(pattern=r"^[^/\\]+\.pdf$")
    resume_sha256: str = Field(pattern=SHA)
    resume_size: int = Field(gt=0, le=10_000_000)
    source_sha256: str = Field(pattern=SHA)
    source_checked_at: AwareDatetime
    history_snapshot_sha256: str = Field(pattern=SHA)
    checks: dict[str, Check]
    answers: list[Answer]

    @model_validator(mode="after")
    def validate_package(self):
        u = urlsplit(str(self.application_url))
        if u.scheme != "https" or u.username or u.password:
            raise ValueError("https_application_url_required")
        if set(self.checks) != CHECKS:
            raise ValueError("all_pilot_checks_required")
        if len({a.field for a in self.answers}) != len(self.answers):
            raise ValueError("duplicate_answer_field")
        return self

    def blockers(self):
        employer_unknowns = CHECKS - {"history", "privacy_consent"}
        return [
            k
            for k, c in self.checks.items()
            if c.status != "pass"
            and not (
                self.eligibility_policy == "application_policy_v2"
                and c.status == "unknown"
                and k in employer_unknowns
            )
        ] + [
            "answer:" + a.field
            for a in self.answers
            if (a.required and not a.value) or (a.value is not None and not a.confirmed)
        ]


class Approval(StrictModel):
    package_sha256: str = Field(pattern=SHA)
    user_approval_sha256: str = Field(pattern=SHA)
    history_clearance_sha256: str = Field(pattern=SHA)
    overlap_pause_sha256: str = Field(pattern=SHA)
    approved_by_user: Literal[True]
    no_prior_or_inflight_application: Literal[True]
    overlapping_submissions_paused: Literal[True]
    human_attended: Literal[True]
    owner: Literal["bear"] = "bear"
    submission_limit: Literal[1] = 1
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    history_checked_at: AwareDatetime
    other_confirmed_today: int = Field(ge=0, strict=True)
    other_pending: int = Field(ge=0, strict=True)
    other_uncertain: int = Field(ge=0, strict=True)


class Result(StrictModel):
    attempt_id: str
    package_sha256: str = Field(pattern=SHA)
    owner: Literal["bear"]
    outcome: Literal["submitted", "not_submitted", "uncertain"]
    occurred_at: AwareDatetime
    # Operator checks the existing Bear conversation and the employer receipt.
    human_witness_sha256: str = Field(pattern=SHA)
    employer_evidence_sha256: str | None = Field(default=None, pattern=SHA)
    employer_confirmation_id: str | None = Field(default=None, min_length=1, max_length=300)


def validate_asset(package, asset):
    if (
        len(asset) != package.resume_size
        or not asset.startswith(b"%PDF-")
        or hashlib.sha256(asset).hexdigest() != package.resume_sha256
    ):
        raise PilotError("approved_asset_mismatch")


def _lock(session):
    u = session.get_bind().url
    if (
        u.get_backend_name() != "postgresql"
        or u.host not in {"localhost", "127.0.0.1"}
        or u.database not in {"careerpilot_test", "careerpilot_first_application_pilot"}
    ):
        raise PilotError("dedicated_pilot_database_required")
    session.execute(text("SELECT pg_advisory_xact_lock(789453126)"))


def _fresh(instant, now, duration):
    return timedelta(0) <= now - instant <= duration


def snapshot(session):
    _lock(session)
    row = session.get(PilotCase, "first-application")
    return None if row is None else {"version": row.version, **deepcopy(row.state)}


def command(session, event_id, expected_version, action, payload, now, asset=None):
    """Local trusted operator only. An event replay returns its original receipt.

    The permit must be checked by a present human immediately before Bear clicks.
    This cannot remotely stop an independent Bear session or authenticate its identity.
    """
    if now.tzinfo is None or not event_id or len(event_id) > 100:
        raise PilotError("valid_event_and_utc_time_required")
    _lock(session)
    request_hash = digest({"version": expected_version, "action": action, "payload": payload})
    previous = session.get(PilotEvent, event_id)
    if previous:
        if previous.request_hash != request_hash:
            raise PilotError("event_id_payload_conflict")
        # Original receipt is historical, never a refreshed permission to act.
        return {**deepcopy(previous.receipt), "replayed": True}
    row = session.get(PilotCase, "first-application")
    if (row.version if row else 0) != expected_version:
        raise PilotError("version_conflict")
    if action == "prepare":
        if row:
            raise PilotError("pilot_already_exists_no_reset_or_second_application")
        package = Package.model_validate(payload)
        validate_asset(package, asset or b"")
        state = {
            "status": "review",
            "package": package.model_dump(mode="json"),
            "package_sha256": digest(package.model_dump(mode="json")),
            "owner": "bear",
            "reservation": "none",
            "attempt_id": None,
            "approval": None,
            "lease_until": None,
            "stopped": False,
        }
        row = PilotCase(id="first-application", version=0, state={})
        session.add(row)
    else:
        if row is None:
            raise PilotError("pilot_missing")
        state = deepcopy(row.state)
        package = Package.model_validate(state["package"])
        if action == "approve":
            approval = Approval.model_validate(payload)
            if state["status"] != "review" or state["stopped"] or package.blockers():
                raise PilotError("readiness_or_stop_gate")
            if approval.package_sha256 != state["package_sha256"]:
                raise PilotError("approval_package_mismatch")
            if (
                not _fresh(approval.issued_at, now, timedelta(minutes=5))
                or not now < approval.expires_at <= approval.issued_at + timedelta(minutes=30)
                or not _fresh(approval.history_checked_at, now, timedelta(minutes=10))
                or not _fresh(package.source_checked_at, now, timedelta(hours=24))
            ):
                raise PilotError("stale_approval_history_or_source")
            if (
                approval.other_confirmed_today + approval.other_pending + approval.other_uncertain
                >= 30
            ):
                raise PilotError("campaign_submission_capacity_exhausted")
            validate_asset(package, asset or b"")
            state.update(status="approved", approval=approval.model_dump(mode="json"))
        elif action in {"claim", "begin"}:
            if state["stopped"] or not state["approval"]:
                raise PilotError("no_active_approval")
            approval = Approval.model_validate(state["approval"])
            if (
                now >= approval.expires_at
                or now.astimezone(ZoneInfo("Asia/Kolkata")).date()
                != approval.issued_at.astimezone(ZoneInfo("Asia/Kolkata")).date()
            ):
                raise PilotError("authorization_expired_or_budget_day_changed")
            if (
                payload.get("package_sha256") != state["package_sha256"]
                or payload.get("owner") != "bear"
            ):
                raise PilotError("package_or_owner_mismatch")
            validate_asset(package, asset or b"")
            if action == "claim":
                if state["status"] != "approved" or state["attempt_id"]:
                    raise PilotError("single_attempt_already_reserved")
                if not _fresh(approval.history_checked_at, now, timedelta(minutes=10)):
                    raise PilotError("history_clearance_stale")
                state.update(
                    status="claimed",
                    reservation="pending",
                    attempt_id=str(uuid4()),
                    lease_until=min(now + timedelta(minutes=10), approval.expires_at).isoformat(),
                )
            else:
                if (
                    state["status"] != "claimed"
                    or payload.get("attempt_id") != state["attempt_id"]
                    or now >= datetime.fromisoformat(state["lease_until"])
                ):
                    raise PilotError("claim_not_valid")
                if (
                    not payload.get("human_witness_sha256")
                    or len(payload["human_witness_sha256"]) != 64
                ):
                    raise PilotError("human_attendance_required")
                state.update(status="processing", began_at=now.isoformat())
        elif action == "stop":
            state["stopped"] = True
            if state["status"] not in {"submitted", "not_submitted"}:
                state["status"] = "uncertain" if state["attempt_id"] else "stopped"
                state["reservation"] = "uncertain" if state["attempt_id"] else "none"
        elif action == "expire":
            if (
                not state["lease_until"]
                or now < datetime.fromisoformat(state["lease_until"])
                or state["status"] not in {"claimed", "processing"}
            ):
                raise PilotError("no_expired_claim")
            state.update(status="uncertain", reservation="uncertain", stopped=True)
        elif action in {"result", "reconcile"}:
            result = Result.model_validate(payload)
            if (
                result.attempt_id != state["attempt_id"]
                or result.package_sha256 != state["package_sha256"]
                or state["status"] not in {"processing", "uncertain"}
            ):
                raise PilotError("result_identity_or_state_mismatch")
            if result.occurred_at > now:
                raise PilotError("future_result")
            if action == "result":
                if (
                    state["status"] != "processing"
                    or state["stopped"]
                    or now >= datetime.fromisoformat(state["lease_until"])
                    or result.occurred_at < datetime.fromisoformat(state["began_at"])
                ):
                    raise PilotError("manual_reconciliation_required")
            elif state["status"] != "uncertain":
                raise PilotError("reconciliation_only_for_uncertain")
            if result.outcome == "submitted" and not (
                result.employer_evidence_sha256 and result.employer_confirmation_id
            ):
                raise PilotError("employer_confirmation_required")
            if result.outcome == "not_submitted" and not result.employer_evidence_sha256:
                raise PilotError("no_submission_evidence_required")
            state.update(
                status=result.outcome,
                result=result.model_dump(mode="json"),
                reservation={
                    "submitted": "confirmed",
                    "not_submitted": "released",
                    "uncertain": "uncertain",
                }[result.outcome],
                stopped=True,
            )
        else:
            raise PilotError("unsupported_pilot_action")
    row.version += 1
    row.state = state
    receipt = {
        "version": row.version,
        "status": state["status"],
        "owner": "bear",
        "package_sha256": state["package_sha256"],
        "attempt_id": state["attempt_id"],
        "reservation": state["reservation"],
        "lease_until": state["lease_until"],
        "stopped": state["stopped"],
        "at": now.isoformat(),
    }
    session.add(
        PilotEvent(id=event_id, request_hash=request_hash, version=row.version, receipt=receipt)
    )
    session.flush()
    return {**receipt, "replayed": False}
