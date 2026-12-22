"""Planning and outreach share a disposable transaction. Dispatch only by explicit POST."""

from copy import deepcopy
from datetime import timedelta
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field, ValidationError

from app.applications.budgets import Limits, configure
from app.applications.domain import ApplicationError, digest
from app.campaigns.authorization import Destination, Manifest
from app.campaigns.outreach import permission
from app.campaigns.store import activate_local
from app.integrations.gmail_controlled_send import ReadAcceptanceApproval
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_domain import Asset, MessagePackage, SendApproval
from app.outreach.execution_models import Operation
from app.repositories.planning import PlanningState, state
from app.workbench import review
from app.workbench.common import Revision
from app.workbench.review import require
from app.workbench.simulation import remaining, runtime


class Decision(Revision):
    key: str = Field(pattern=r"^review-[a-zA-Z0-9_-]{16,80}$")
    revision: int = Field(ge=1)
    action: Literal["approve", "simulate", "recover", "reconcile"]
    binding: str = Field(pattern="^[a-f0-9]{64}$")
    operation: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,80}$")


def proposal(demo, item, op):
    proof = item["proof"]
    now = demo.now
    from app.campaigns.followups import FOLLOWUP_BODY

    expiry = now + (timedelta(days=14) if demo.followup_policy else timedelta(minutes=10))
    doc = item["attachment"]
    base = next((v["id"] for v in item["documents"] if v["base"]), None)
    require(doc or base, "verified_resume_required")
    clearance = proof["clearance"]
    return Manifest(
        campaign_id=op,
        candidate_ref="sandbox-student",
        candidate_snapshot_sha256=digest([demo.owner, item["profileVersion"], item["claims"]]),
        availability_sha256=digest(item["claims"]),
        starts_at=now,
        expires_at=expiry,
        actions=["outreach", "monitor"],
        roles=[item["title"]],
        locations=[item["scope"]["location"] or "unspecified"],
        resume_hashes={"sde": doc["sha256"] if doc else base},
        outreach_resume_hashes=[doc["sha256"]] if doc else [],
        outreach_account_sha256=digest(demo.sender.casefold()),
        followup_policy=demo.followup_policy,
        verified_contact_hashes=[digest(clearance)]
        + (
            [
                digest(
                    {
                        k: clearance[k]
                        for k in (
                            "recipient",
                            "company_domain",
                            "professional",
                            "source_evidence_sha256",
                        )
                    }
                )
            ]
            if demo.followup_policy
            else []
        ),
        answer_hashes={k: digest(item[k]) for k in ("subject", "body")}
        | (dict(followup=digest(FOLLOWUP_BODY)) if demo.followup_policy else {}),
        outreach_limit=demo.limit,
        outreach_weekdays_only=demo.weekdays,
        application_limit=0,
        destinations=[
            Destination(
                origin="https://" + proof["domain"],
                path_prefix="/simulation",
                policy_evidence_sha256=proof["stamp"],
                policy_expires_at=expiry,
            )
        ],
    )


def inputs(app, s, row, item, demo):
    require(
        item["owner"] == demo.owner and item["simulation"] and not item["holds"], "blocked_review"
    )
    from sqlalchemy import func, select

    from app.models import IncomingCommunication

    require(
        not s.scalar(
            select(IncomingCommunication.id)
            .where(
                IncomingCommunication.account == demo.sender,
                func.lower(IncomingCommunication.original["sender"].as_string())
                == item["recipient"].casefold(),
            )
            .limit(1)
        ),
        "prior_inbound_correspondence",
    )
    view = app.state.profiles.read_in(s)
    doc = item["attachment"]
    request = review.Review(
        key=item["key"],
        version=row.version,
        revision=item["revision"],
        subject=item["subject"],
        body=item["body"],
        recipient=item["recipient"],
        document=doc["sha256"] if doc else None,
    )
    fresh = review.render(app, s, row.data, view, request, item)
    changed = review.changes(item, fresh)
    require(not changed, "changed_" + "_".join(changed))
    require(not fresh["holds"], "review_on_hold")
    require(
        item["recipient"].endswith(".invalid")
        and item["sender"] == demo.sender
        and item["proof"]["recipient"] == item["recipient"],
        "invalid_fixture_address",
    )
    require(
        item["scope"]["role"] == fresh["scope"]["role"]
        and item["scope"]["location"] == fresh["scope"]["location"]
        and not item["scope"]["proposal"],
        "scope_changed",
    )
    assets = {}
    attachments = []
    if doc:
        _, raw = review.original(app, row.data, view, doc["sha256"])
        assets[doc["filename"]] = raw
        attachments = [Asset(**{k: doc[k] for k in ("filename", "size_bytes", "sha256")})]
    elif not item["optional"]:
        raise HTTPException(409, "attachment_required")
    op = "sim-" + digest([demo.owner, item["key"], item["revision"], item["binding"]])[:44]
    seal = digest(
        [
            "simulation.v1",
            op,
            demo.owner,
            item["roleKey"],
            item["kind"],
            item["scope"],
            item["binding"],
            demo.limit,
            demo.weekdays,
            demo.followup_policy,
        ]
    )
    p = MessagePackage(
        account=demo.sender,
        recipient=item["recipient"],
        company_domain=item["proof"]["domain"],
        subject=item["subject"],
        body=item["body"],
        attachments=attachments,
        source_review_hash=seal,
    )
    return op, p, assets


def approve(s, demo, item, op, p, assets):
    require(not item.get("approval") and remaining(demo, s) > 0, "refresh_approval_or_capacity")
    manifest = proposal(demo, item, op)
    budget = "sandbox-" + op
    configure(s, budget, Limits(outreach=demo.limit, submission=0), now=demo.now)
    activate_local(s, budget, manifest, manifest.fingerprint(), now=demo.now)
    a = permission(
        s, budget, p, op, contact_evidence=item["proof"]["clearance"], now=demo.now, assets=assets
    )
    item.update(
        approval=a.model_dump(mode="json"),
        approvedUntil=a.expires_at.isoformat(),
        packageHash=a.package_sha256,
        rawHash=a.raw_sha256,
        operationId=op,
    )


def status(item, operation):
    if operation:
        data = operation.data
        item.update(
            status=operation.status,
            delivery=data["delivery"],
            accepted=operation.status == "accepted",
            receipt=(data.get("receipt") or {}).get("id")
            if operation.status == "accepted"
            else None,
        )
    return item


def projects(s, demo, items):
    from sqlalchemy import select

    ids = [v["operationId"] for v in items if v.get("operationId")]
    operations = (
        {v.id: v for v in s.scalars(select(Operation).where(Operation.id.in_(ids)))}
        if demo and ids
        else {}
    )
    capacity = remaining(demo, s)
    return [project(s, demo, item, operations, capacity) for item in items]


def project(s, demo, item, operations=None, capacity=None):
    result = deepcopy(item)
    if item.get("operationId") and demo:
        operation = (
            s.get(Operation, item["operationId"])
            if operations is None
            else operations.get(item["operationId"])
        )
        status(result, operation)
        if operation and result.get("accepted"):
            from app.workbench.mail_review import summary

            result["timeline"] = {
                **result.get("timeline", {}),
                **summary(operation.data.get("monitoring", {}), demo.now),
            }
    result["remaining"] = remaining(demo, s) if capacity is None else capacity
    return review.public(result)


def store(row, item):
    local = deepcopy(row.data["workbench"])
    local["drafts"][item["key"]] = item
    row.data = {**row.data, "workbench": local}
    row.version += 1


def verify(app, guard, op, token):
    with app.state.sessions() as s:
        demo = runtime(app, s)
        require(demo and guard["token"] == token, "stale_claim")
        row = s.get(PlanningState, "operator")
        item = review.reviews(row.data["workbench"])[guard["key"]]
        require(
            item["claim"] == token
            and item["status"] == "reserved"
            and item["operationId"] == op
            and digest(item["approval"]) == guard["approval"],
            "changed_approval",
        )
        current, p, _ = inputs(app, s, row, item, demo)
        require(
            current == op and item["approval"]["package_sha256"] == p.fingerprint(),
            "changed_package",
        )


def act(app, req):
    sessions = app.state.sessions
    with sessions.begin() as s:
        demo = runtime(app, s)
        require(demo, "simulation_unavailable")
        row = state(s)
        item = deepcopy(review.reviews(row.data.get("workbench", {})).get(req.key))
        require(
            item
            and item["revision"] == req.revision
            and item["binding"] == req.binding
            and item["owner"] == demo.owner
            and item["simulation"],
            "reload_review",
        )
        ledger.lock(s)
        prior = row.data.get("simulation_requests", {})
        signature = digest(req.model_dump())
        if req.operation in prior:
            require(prior[req.operation] == signature, "operation_conflict")
            return project(s, demo, item)
        require(row.version == req.version, "reload_workspace")
        if req.action in {"approve", "simulate"}:
            require(item["status"] == "review", "review_closed")
        else:
            require(item.get("approval") and item.get("operationId"))
        if req.action != "reconcile":
            op, p, assets = inputs(app, s, row, item, demo)
        if req.action == "approve":
            approve(s, demo, item, op, p, assets)
        elif req.action == "reconcile":
            op = item["operationId"]
            current = s.get(Operation, op)
            require(current and current.status == "uncertain", "uncertain_only")
            observed = demo.transport.observed(op)
            read = ReadAcceptanceApproval(
                action="reconcile_exact_outreach_acceptance",
                approved=True,
                account=demo.sender,
                operation_id=op,
                package_sha256=item["packageHash"],
                message_id=observed["resource"]["id"],
                starts_at=demo.now,
                expires_at=demo.now + timedelta(minutes=1),
            )
            read.check(demo.now)
        else:
            require(item.get("approval") and item["operationId"] == op, "approval_required")
            approval = SendApproval.model_validate(item["approval"])
            token = uuid4().hex
            guard = dict(key=item["key"], token=token, approval=digest(item["approval"]))
            current = s.get(Operation, op)
            if req.action == "recover":
                require(
                    current
                    and current.status == "reserved"
                    and current.data["chat_binding"]["token"] == item.get("claim"),
                    "not_recoverable",
                )
                approval.check(demo.now)
                current.data = {**current.data, "chat_binding": guard}
                ledger.event(s, demo.sender, "simulation_claim_replaced", {}, op, demo.now)
            else:
                require(not current, "operation_exists")
                reserved = ledger.reserve(
                    s, p, approval, demo.now, assets=assets, chat_binding=guard
                )
                require(reserved["operation_id"] == op, "duplicate_contact")
            item.update(status="reserved", claim=token)
        store(row, item)
        row.data = {
            **row.data,
            "simulation_requests": dict(list({**prior, req.operation: signature}.items())[-400:]),
        }
        if req.action == "approve":
            return project(s, demo, item)

    failure = None
    try:
        if req.action == "reconcile":
            ledger.reconcile(sessions, op, demo.transport, read, clock=lambda: demo.now)
        else:
            ledger.dispatch(
                sessions,
                op,
                demo.transport,
                clock=lambda: demo.now,
                assets=assets,
                verify_chat=lambda g: verify(app, g, op, token),
            )
    except PermissionError:
        raise HTTPException(401, "local_login_required") from None
    except (CommunicationError, ApplicationError, HTTPException, ValueError) as exc:
        failure = exc.detail if isinstance(exc, HTTPException) else str(exc)
        if not isinstance(failure, str) or not failure.replace("_", "").isalnum():
            failure = "check_evidence"
    with sessions.begin() as s:
        require(runtime(app, s) is demo)
        row = state(s)
        ledger.lock(s)
        saved = deepcopy(review.reviews(row.data["workbench"])[req.key])
        require(saved.get("claim") == item.get("claim"), "stale_claim")
        status(saved, s.get(Operation, op))
        if failure and saved["status"] == "reserved":
            saved["holds"] = [failure.replace("_", " ")]
        store(row, saved)
        return project(s, demo, saved)


def install(router, app):
    @router.post("/outreach/simulation")
    def simulation(req: Decision):
        if not review.enabled():
            raise HTTPException(404)
        try:
            return act(app, req)
        except (ApplicationError, CommunicationError, ValidationError):
            raise HTTPException(409, "simulation_held") from None
