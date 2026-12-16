"""Authenticated local dashboard integration; no live execution configuration or transports."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from app.applications.budgets import Limits, bind, configure, usage
from app.applications.domain import ApplicationError
from app.applications.preparation import Package
from app.applications.service import Command, create_application, execute, snapshot
from app.browser.control import control
from app.browser.independent import (
    BUDGET,
    PORTAL,
    AttendedApproval,
    AttendedPortal,
    baseline,
    set_baseline,
    synthetic_preparation,
)
from app.browser.submission import MockApproval
from app.browser.worker import enqueue
from app.matching.schemas import StrictModel
from app.models import Application, ApplicationHistory, CampaignBudget, QueueOutbox


class Prepare(StrictModel):
    operation_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Baseline(StrictModel):
    simulated: Literal[True]
    contained: bool
    outstanding: int | None = Field(default=None, ge=0, le=10000)
    evidence_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Approval(StrictModel):
    expected_version: int = Field(ge=1)
    attended: AttendedApproval


def prepare_case(sessions, operation_id):
    event = "independent:" + operation_id
    now = datetime.now(UTC)
    data, p = synthetic_preparation(now)
    with sessions.begin() as s:
        control(s)  # Existing isolated-database guard, no production connection accepted.
        previous = s.get(ApplicationHistory, event)
        if previous:
            return snapshot(s.get(Application, previous.application_id))
        if s.get(CampaignBudget, BUDGET) is None:
            configure(s, BUDGET, Limits())
        data.campaign_ref = "sandbox-independent"
        p.bundle["campaign"]["campaign_id"] = data.campaign_ref
        bind(s, data.campaign_ref, BUDGET)
        row = create_application(s, data, event, now)
        for action, extra in [
            ("transition", {"target": "evaluating"}),
            ("prepare", {"preparation": p}),
        ]:
            row = execute(
                s,
                row["application_id"],
                Command(
                    event_id=event + ":" + action,
                    expected_version=row["version"],
                    actor="manual" if action == "transition" else "careerpilot",
                    action=action,
                    **extra,
                ),
                now,
                outbox_destination="browser.audit",
            )
        return row


def preview_case(sessions, application_id):
    with sessions.begin() as s:
        control(s)
        row = s.get(Application, application_id)
        if row is None or row.campaign_ref != "sandbox-independent" or not row.package:
            raise ApplicationError("independent_prepared_application_required")
        p = Package.model_validate(row.package)
    with AttendedPortal() as browser:
        return browser.package_preview(p)


def approve_case(sessions, application_id, body):
    a = body.attended
    if a.application_id != application_id:
        raise ApplicationError("approval_application_mismatch")
    preview = preview_case(sessions, application_id)
    if preview["preview_sha256"] != a.preview_hash:
        raise ApplicationError("preview_changed_review_again")
    job = "browser:independent" + application_id.replace("-", "")
    with sessions.begin() as s:
        control(s)
        old = s.get(QueueOutbox, job)
        if old:
            if old.payload["request"].get("attended_approval") != a.model_dump(mode="json"):
                raise ApplicationError("idempotency_key_reused")
            return {"job_id": job, "state": old.payload["state"], "replayed": True}
        row = execute(
            s,
            application_id,
            Command(
                event_id=job + ":approve",
                expected_version=body.expected_version,
                actor="manual",
                action="approve",
                package_hash=a.package_hash,
            ),
            outbox_destination="browser.audit",
        )
        mock = MockApproval(
            action="local_mock_submit",
            application_id=application_id,
            package_hash=a.package_hash,
            preview_hash=a.preview_hash,
            portal=PORTAL,
            expires_at=a.expires_at,
        ).model_dump(mode="json")
        state = enqueue(
            s,
            application_id,
            row["version"],
            a.package_hash,
            preview,
            a.preview_hash,
            job,
            mock_approval=mock,
            attended_approval=a.model_dump(mode="json"),
        )
        return {"job_id": job, "state": state["state"], "replayed": False}


def readiness(sessions):
    from zoneinfo import ZoneInfo

    with sessions.begin() as s:
        c = control(s)
        b = baseline(s)
        day = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        used = usage(s, BUDGET, "submission", day)
        blockers = []
        if c.stopped:
            blockers.append("local_stop_active")
        if b is None or b["outstanding"] is None:
            blockers.append("local_legacy_capacity_unknown")
        if b is None or not b["contained"]:
            blockers.append("local_legacy_containment_unverified")
        if b and (datetime.now(UTC) - datetime.fromisoformat(b["at"])).total_seconds() > 1800:
            blockers.append("local_baseline_expired")
        remaining = (
            None if not b or b["outstanding"] is None else max(0, 30 - used - b["outstanding"])
        )
        if remaining == 0:
            blockers.append("local_capacity_exhausted")
        rows = s.scalars(
            select(Application).where(Application.campaign_ref == "sandbox-independent")
        ).all()
        jobs = s.scalars(
            select(QueueOutbox).where(
                QueueOutbox.payload["_destination"].as_string() == "browser.preview"
            )
        ).all()
        return {
            "owner": "careerpilot",
            "mode": "local_synthetic_only",
            "real_execution_enabled": False,
            "future_production_ledger": "careerpilot_applications",
            "production_ledger_provisioned": False,
            "production_capacity": None,
            "production_blockers": [
                "legacy_capacity_unknown",
                "legacy_execution_uncontained",
                "exact_real_action_approval_missing",
                "real_transport_cutover_unverified",
            ],
            "stopped": c.stopped,
            "control_generation": c.generation,
            "local_blockers": blockers,
            "local_baseline": b,
            "local_reserved_or_consumed": used,
            "local_remaining_capacity": remaining,
            "applications": [snapshot(r) for r in rows],
            "jobs": [
                {
                    "id": r.id,
                    "state": r.payload["state"],
                    "result": r.payload.get("result"),
                    "application_id": r.application_id,
                }
                for r in jobs
                if r.payload["request"]["preview"]["portal"] == PORTAL
            ],
        }


def install(app, sessions):
    from app.browser.submission import publish
    from app.browser.supervised import run_owned

    @app.post("/api/independent/run/{job_id}")
    def run(job_id: str):
        with sessions.begin() as s:
            control(s)
            row = s.get(QueueOutbox, job_id)
            if (
                row is None
                or row.payload.get("request", {}).get("preview", {}).get("portal") != PORTAL
            ):
                raise ApplicationError("independent_job_required")
        execution = run_owned(sessions, job_id)
        published = publish(sessions)
        return {"execution": execution, "published": published, "status": readiness(sessions)}

    @app.get("/api/independent")
    def status():
        return readiness(sessions)

    @app.post("/api/independent/baseline")
    def local_baseline(body: Baseline):
        with sessions.begin() as s:
            set_baseline(
                s,
                outstanding=body.outstanding,
                contained=body.contained,
                evidence=body.evidence_sha256,
                simulated=body.simulated,
            )
        return readiness(sessions)

    @app.post("/api/independent/prepare")
    def prepare(body: Prepare):
        return prepare_case(sessions, body.operation_id)

    @app.get("/api/independent/preview/{application_id}")
    def preview(application_id: str):
        return preview_case(sessions, application_id)

    @app.post("/api/independent/approve/{application_id}")
    def approve(application_id: str, body: Approval):
        return approve_case(sessions, application_id, body)
