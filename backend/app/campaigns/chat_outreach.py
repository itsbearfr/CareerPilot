"""Human chat requests reuse canonical outreach dispatch, never a model/Gmail shortcut."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import Field
from sqlalchemy import select, text

from app.applications.domain import digest
from app.applications.production import BUDGET
from app.campaigns.authorization import require
from app.campaigns.store import authority
from app.matching.schemas import StrictModel
from app.outreach.execution_models import Operation
from app.repositories.planning import state


class Preview(StrictModel):
    count: int = Field(default=1, ge=1, le=20)
    target: str = Field(default="", max_length=150)


class Prepare(Preview):
    operation_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,100}$")


class Request(Prepare):
    selection_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


def plan(host, request, now=None):
    now = now or datetime.now(UTC)
    if not host.config.get("workspace_outreach_commands_enabled", False):
        return {
            "status": "disabled",
            "candidates": [],
            "sent": 0,
            "reason": "chat_outreach_not_activated",
        }
    status = host.status()
    if not status.get("outreach_active"):
        return {"status": "held", "candidates": [], "sent": 0, "reason": "stop_or_expiry"}
    with host.sessions.begin() as s:
        manifest, _ = authority(s, BUDGET, "outreach", now)
        if now.astimezone(ZoneInfo("Asia/Kolkata")).weekday() >= 5 and (
            getattr(manifest, "outreach_weekdays_only", True)
            or status.get("outreach_weekdays_only", True)
        ):
            return {"status": "held", "candidates": [], "sent": 0, "reason": "weekday_only_policy"}
        data = state(s).data
        queued = deepcopy(data.get("outreach_candidates", []))
        held = {
            operation
            for entry in data.get("chat_outreach_requests", {}).values()
            if entry.get("status") in {"dispatching", "reconciliation_required"}
            for operation in entry.get("selected_operations", [])
        }
    with host.outreach_sessions() as s:
        recorded = set(s.scalars(select(Operation.id)))
    selected = []
    for item in queued:
        if item["operation_id"] in recorded or item["operation_id"] in held:
            continue
        p = item.get("package", {})
        if p.get("reply"):
            continue  # Follow-ups remain on their existing monitored schedule.
        try:
            seen = datetime.fromisoformat(item.get("source_observed_at", ""))
            fresh = seen.tzinfo is not None and timedelta(0) <= now - seen < timedelta(days=1)
        except (TypeError, ValueError):
            fresh = False
        if not fresh or not item.get("contact", {}).get("professional"):
            continue
        target = request.target.casefold().strip()
        if target and target not in {
            str(p.get("company_domain", "")).casefold(),
            str(p.get("recipient", "")).casefold(),
            str(item.get("company", "")).casefold(),
        }:
            continue
        selected.append(item)
    selected = selected[: min(request.count, max(0, status.get("remaining", 0)))]
    selection_hash = digest(
        {
            "manifest": manifest.fingerprint(),
            "items": selected,
            "count": request.count,
            "target": request.target,
            "day": str(now.astimezone(ZoneInfo("Asia/Kolkata")).date()),
        }
    )
    return {
        "status": "preview" if selected else "held",
        "sent": 0,
        "reason": "fresh_per_send_checks_required"
        if selected
        else (
            "daily_capacity_exhausted"
            if status.get("remaining", 0) <= 0
            else "no_fresh_verified_contact"
        ),
        "remaining": status.get("remaining"),
        "selection_hash": selection_hash,
        "candidates": [
            {
                "operation_id": x["operation_id"],
                "company": x["package"]["company_domain"],
                "recipient": x["package"]["recipient"],
                "subject": x["package"]["subject"],
            }
            for x in selected
        ],
        "_items": selected,
    }


def public_plan(value):
    return {k: v for k, v in value.items() if not k.startswith("_")}


def prepare(host, request):
    """Explicit send commands may refresh contacts; this endpoint never sends mail."""
    with host.sessions.kw["bind"].connect() as connection:
        locked = connection.scalar(
            text("SELECT pg_try_advisory_lock(hashtextextended('autonomous-hourly-host',0))")
        )
        connection.commit()
        if not locked:
            return {"status": "busy", "sent": 0, "reason": "hourly_campaign_already_running"}
        try:
            fingerprint = digest(request.model_dump())
            with host.sessions.begin() as s:
                row = state(s)
                old = row.data.get("chat_outreach_preparations", {}).get(request.operation_id)
                if old:
                    require(old["request_hash"] == fingerprint, "chat_request_identity_conflict")
                    return old.get("result") or {
                        "status": "held",
                        "sent": 0,
                        "reason": "verification_interrupted_no_send",
                    }
            selection = plan(host, request)
            if selection.get("reason") != "no_fresh_verified_contact":
                return public_plan(selection)
            require(
                host.config.get("incremental_contact_verification") is True,
                "contact_verification_not_activated",
            )
            with host.sessions.begin() as s:
                row = state(s)
                entry = {
                    "request_hash": fingerprint,
                    "status": "verifying",
                    "at": datetime.now(UTC).isoformat(),
                }
                row.data = {
                    **row.data,
                    "chat_outreach_preparations": {
                        **row.data.get("chat_outreach_preparations", {}),
                        request.operation_id: entry,
                    },
                }
                row.version += 1
            try:
                from app.campaigns.contact_verification import verify_window

                check = verify_window(host)
                host.enroll_contacts()  # Verified facts and existing campaign authority only.
                result = public_plan(plan(host, request))
                result["verification"] = {
                    k: check[k]
                    for k in ("status", "checked", "verified", "requests", "next_check_at")
                    if k in check
                }
                if (
                    not result.get("candidates")
                    and result.get("reason") == "no_fresh_verified_contact"
                ):
                    result["reason"] = (
                        "verification_hourly_budget_used"
                        if check.get("status") == "deferred"
                        else "verification_no_eligible_contact"
                    )
            except Exception:
                result = {"status": "held", "sent": 0, "reason": "verification_unavailable_no_send"}
            with host.sessions.begin() as s:
                row = state(s)
                row.data = {
                    **row.data,
                    "chat_outreach_preparations": {
                        **row.data.get("chat_outreach_preparations", {}),
                        request.operation_id: {**entry, "status": "complete", "result": result},
                    },
                }
                row.version += 1
            return result
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(hashtextextended('autonomous-hourly-host',0))")
            )
            connection.commit()


def check_request(host, binding, operation_id):
    """Recheck the exact user command. A model or a scheduled tick cannot supply it."""
    require(
        host.config.get("workspace_outreach_commands_enabled") is True
        and host.config.get("monitoring_enabled") is True,
        "chat_command_not_active",
    )
    with host.sessions.begin() as s:
        data = state(s).data
        entry = data.get("chat_outreach_requests", {}).get(binding["id"], {})
        current = [
            item
            for item in data.get("outreach_candidates", [])
            if item.get("operation_id") == operation_id
        ]
        require(
            entry.get("status") == "dispatching"
            and entry.get("actor") == "authenticated_user_chat"
            and entry.get("request_hash") == binding["request"]
            and operation_id in entry.get("selected_operations", [])
            and len(current) == 1
            and digest(current[0]) == binding["item"],
            "chat_command_changed",
        )


def execute(host, request):
    # Same lock as hourly execution, and durable request intent before any external call.
    with host.sessions.kw["bind"].connect() as connection:
        locked = connection.scalar(
            text("SELECT pg_try_advisory_lock(hashtextextended('autonomous-hourly-host',0))")
        )
        connection.commit()
        if not locked:
            return {"status": "busy", "sent": 0, "reason": "hourly_campaign_already_running"}
        try:
            fingerprint = digest(request.model_dump())
            with host.sessions.begin() as s:
                previous = state(s).data.get("chat_outreach_requests", {}).get(request.operation_id)
                if previous:
                    require(
                        previous["request_hash"] == fingerprint, "chat_request_identity_conflict"
                    )
                    return (
                        {**previous["result"], "replayed_without_dispatch": True}
                        if previous.get("result")
                        else {
                            "status": "reconciliation_required",
                            "sent": None,
                            "replayed_without_dispatch": True,
                        }
                    )
            selection = plan(host, request)
            require(
                selection.get("selection_hash") == request.selection_hash,
                "outreach_selection_changed",
            )
            require(bool(selection.get("_items")), "no_fresh_enrolled_contact_or_capacity")
            require(host.config.get("monitoring_enabled") is True, "monitoring_required")
            with host.sessions.begin() as s:
                row = state(s)
                entry = {
                    "request_hash": fingerprint,
                    "status": "dispatching",
                    "at": datetime.now(UTC).isoformat(),
                    "selected_operations": [x["operation_id"] for x in selection["_items"]],
                    "actor": "authenticated_user_chat",
                }
                row.data = {
                    **row.data,
                    "chat_outreach_requests": {
                        **row.data.get("chat_outreach_requests", {}),
                        request.operation_id: entry,
                    },
                }
                row.version += 1
            outcomes = []
            try:
                monitor = host.monitor()
                require(
                    monitor.get("status") == "complete" and monitor.get("coverage_gaps") == 0,
                    "fresh_monitoring_required",
                )
                for item in selection["_items"]:
                    # Existing method verifies authority, package/assets, current company history,
                    # STOP, daily reservation, opt-outs and acceptance.
                    # It never resends uncertainty.
                    binding = dict(id=request.operation_id, request=fingerprint, item=digest(item))
                    outcome = host.send_candidate({**item, "_chat_binding": binding})
                    outcomes.append(
                        {
                            "operation_id": item["operation_id"],
                            "status": outcome.get("status"),
                            "replayed_without_dispatch": outcome.get(
                                "replayed_without_dispatch", False
                            ),
                        }
                    )
                    if outcome.get("status") != "accepted":
                        break
                result = {
                    "status": "completed",
                    "outcomes": outcomes,
                    "sent": sum(
                        x["status"] == "accepted" and not x["replayed_without_dispatch"]
                        for x in outcomes
                    ),
                    "operation_id": request.operation_id,
                }
            except Exception:
                result = {
                    "status": "reconciliation_required",
                    "outcomes": outcomes,
                    "sent": None,
                    "operation_id": request.operation_id,
                    "reason": "per_send_check_or_outcome_requires_review",
                }
            with host.sessions.begin() as s:
                row = state(s)
                entry.update(status=result["status"], result=result)
                row.data = {
                    **row.data,
                    "chat_outreach_requests": {
                        **row.data.get("chat_outreach_requests", {}),
                        request.operation_id: entry,
                    },
                }
                row.version += 1
            return result
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(hashtextextended('autonomous-hourly-host',0))")
            )
            connection.commit()


def install(app, host_factory):
    @app.post("/api/workflows/outreach-preview")
    def preview(body: Preview):
        return public_plan(plan(host_factory(), body))

    @app.post("/api/workflows/outreach-prepare")
    def prepare_request(body: Prepare):
        return prepare(host_factory(), body)

    @app.post("/api/workflows/outreach-request")
    def request(body: Request):
        return execute(host_factory(), body)
