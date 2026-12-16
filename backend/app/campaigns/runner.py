"""Campaign execution on the canonical lifecycle; unsupported work never halts a batch."""

from datetime import UTC, datetime

from sqlalchemy import select

from app.applications.budgets import bound_budget
from app.applications.domain import ApplicationError, Owner, Status, digest, require_transition
from app.applications.preparation import Package
from app.applications.service import record
from app.browser.control import control
from app.browser.worker import AUDIT, enqueue
from app.campaigns.authorization import ApplicationScope, require, validate_application
from app.campaigns.store import authority
from app.models import Application, QueueOutbox


def validate_bound(session, app, binding, now):
    manifest, fence = authority(
        session, bound_budget(session, app.campaign_ref), "apply", now, binding
    )
    scope = ApplicationScope.model_validate(binding["scope"])
    p = Package.model_validate(app.package)
    require(p.package_hash == p.content_hash() == scope.package_sha256, "package_binding_changed")
    require(
        scope.candidate_ref == app.candidate_ref
        and scope.url == app.application_url
        and scope.role == app.title
        and p.resume is not None
        and scope.resume_sha256 == p.resume.sha256
        and scope.resume_family == p.resume.family,
        "campaign_application_binding_changed",
    )
    require(
        scope.answers == {a.key: a.text for a in p.answers}
        and not p.blockers
        and p.eligibility == scope.eligibility == "eligible",
        "campaign_answers_changed",
    )
    validate_application(manifest, scope, now)
    return fence


def queue_application(session, application_id, scope, preview, *, now=None):
    """Derive exact per-operation permission from a standing grant, not a human package click."""
    now = now or datetime.now(UTC)
    c = control(session)
    require(not c.stopped, "browser_stopped")
    app = session.scalar(
        select(Application).where(Application.id == application_id).with_for_update()
    )
    require(
        app is not None and app.mode == "sandbox" and app.owner == "careerpilot",
        "local_campaign_application_required",
    )
    manifest, fence = authority(session, bound_budget(session, app.campaign_ref), "apply", now)
    binding = {**fence, "scope": scope.model_dump(mode="json")}
    validate_bound(session, app, binding, now)
    job_id = "browser:campaign-" + digest([app.id, scope.package_sha256])[:32]
    old = session.get(QueueOutbox, job_id)
    if old:
        require(
            old.payload["request"].get("campaign_authority") == binding,
            "campaign_job_replay_conflict",
        )
        return old.payload
    require(app.status == Status.PREPARED, "campaign_prepared_application_required")
    require_transition(app.status, Status.APPROVED)
    before = app.status
    app.status, app.approved_hash = Status.APPROVED, scope.package_sha256
    app.version += 1
    record(
        session,
        app,
        job_id + ":authority",
        digest(binding),
        Owner.CAREERPILOT,
        "campaign_approval",
        before,
        now,
        extras={"campaign_authority": fence},
        outbox_destination=AUDIT,
    )
    expiry = min(manifest.expires_at, Package.model_validate(app.package).expires_at)
    # Existing mock approval contract remains intact; generated internally under the campaign.
    permit = {
        "action": "local_mock_submit",
        "application_id": app.id,
        "package_hash": scope.package_sha256,
        "preview_hash": preview["preview_sha256"],
        "portal": preview["portal"],
        "max_submissions": 1,
        "simulated": True,
        "expires_at": expiry.isoformat(),
    }
    return enqueue(
        session,
        app.id,
        app.version,
        scope.package_sha256,
        preview,
        preview["preview_sha256"],
        job_id,
        mock_approval=permit,
        campaign_authority=binding,
        now=now,
    )


def route_batch(sessions, items):
    """Atomic per-op admission with durable manual queue; one failed role does not stop others.

    Packages come from the existing discovery/matching/preparation pipeline. No exception
    text, candidate answers or portal prose is copied into a public report.
    """
    report = {"queued": [], "intervention": [], "faults": []}
    for item in items:
        app_id = item["application_id"]
        try:
            with sessions.begin() as session:
                value = queue_application(session, app_id, item["scope"], item["preview"])
            report["queued"].append({"application_id": app_id, "state": value["state"]})
        except (ApplicationError, ValueError) as exc:
            reason = str(exc) if isinstance(exc, ApplicationError) else "invalid_campaign_input"
            with sessions.begin() as session:
                control(session)
                app = session.scalar(
                    select(Application).where(Application.id == app_id).with_for_update()
                )
                if app is not None and app.mode == "sandbox" and app.status == "prepared":
                    # Audit destination is never the live Sheets queue. No attempt/reservation.
                    key = "campaign-hold:" + digest([app.id, app.version, reason])[:40]
                    if session.get(QueueOutbox, key) is None:
                        app.next_action = "campaign_intervention"
                        app.blockers = sorted(set([*app.blockers, reason]))
                        record(
                            session,
                            app,
                            key,
                            digest(reason),
                            Owner.CAREERPILOT,
                            "campaign_intervention",
                            app.status,
                            datetime.now(UTC),
                            outbox_destination=AUDIT,
                        )
            report["intervention"].append({"application_id": app_id, "reason": reason})
        except Exception:
            # Storage outage is not evidence of ineligibility or a safe retry.
            report["faults"].append(
                {"application_id": app_id, "reason": "admission_storage_failure"}
            )
    return report
