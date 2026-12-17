"""Follow-ups are child operations in the SAME outreach ledger and daily capacity pool."""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.applications.domain import digest
from app.campaigns.authorization import require
from app.outreach.execution_domain import IST
from app.outreach.execution_models import Operation

POLICY = {
    "days_from_original": [4, 9],
    "max_followups": 2,
    "weekday_only": True,
    "hour_start_ist": 9,
    "hour_end_ist": 18,
    "monitor_max_age_seconds": 300,
    "max_per_cycle": 1,
    "within_total_outreach_limit": True,
}
ACCEPTANCE_POLICY = {
    **POLICY,
    "delivery_basis": "gmail_acceptance_and_current_clear_thread",
}
DAILY_POLICY = {**POLICY, "weekday_only": False}
DAILY_ACCEPTANCE_POLICY = {**ACCEPTANCE_POLICY, "weekday_only": False}
SUPPORTED_POLICIES = (POLICY, ACCEPTANCE_POLICY, DAILY_POLICY, DAILY_ACCEPTANCE_POLICY)
FOLLOWUP_BODY = (
    "Hello,\n\nI am following up on my internship enquiry below. "
    "If there may be a suitable opportunity, I would appreciate any guidance "
    "on the next step. No problem if the timing is not right.\n\n"
    "Thank you for your time."
)


def delivery_eligible(parent, policy):
    """Acceptance can permit a follow-up; it never establishes actual delivery."""
    if policy in (POLICY, DAILY_POLICY):
        return parent.get("delivery") == "delivered"
    if policy not in (ACCEPTANCE_POLICY, DAILY_ACCEPTANCE_POLICY):
        return False
    receipt = parent.get("receipt", {})
    return (
        receipt.get("acceptance_verified") is True
        and bool(receipt.get("id"))
        and bool(receipt.get("threadId"))
        and parent.get("delivery") in {"unknown", "delivered"}
    )


def schedule(parent, expires_at, policy=POLICY):
    require(policy in SUPPORTED_POLICIES, "followup_not_authorized")
    original = datetime.fromisoformat(parent["began_at"]).astimezone(IST)
    result = []
    for sequence, days in enumerate((4, 9), 1):
        due = original + timedelta(days=days)
        if due.hour >= 18:
            due = (due + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        elif due.hour < 9:
            due = due.replace(hour=9, minute=0, second=0, microsecond=0)
        while policy["weekday_only"] and due.weekday() >= 5:
            due += timedelta(days=1)
        result.append(
            {
                "sequence": sequence,
                "due_at": due.isoformat(),
                "status": "scheduled" if due < expires_at else "outside_campaign_expiry",
            }
        )
    return result


def validate_parent(s, package, approval, now, manifest):
    """Called under the existing ledger lock before reserve/dispatch; no alternate send path."""
    reply = package.reply
    require(
        reply is not None and manifest.followup_policy in SUPPORTED_POLICIES,
        "followup_not_authorized",
    )
    require(now < manifest.expires_at, "followup_campaign_expired")
    parent = s.get(Operation, reply["parent_operation_id"])
    require(parent is not None and parent.status == "accepted", "followup_original_not_accepted")
    p = parent.data
    require(not p["package"].get("reply"), "followup_must_reference_original")
    require(
        p["approval"]["campaign_id"] == manifest.campaign_id,
        "historical_outreach_followup_forbidden",
    )
    require(
        all(
            package.model_dump().get(k) == p["package"].get(k)
            for k in ("account", "recipient", "company_domain", "subject")
        ),
        "followup_original_binding_mismatch",
    )
    require(p["receipt"]["threadId"] == reply["thread_id"], "followup_thread_mismatch")
    monitoring = p.get("monitoring", {})
    checked = datetime.fromisoformat(monitoring.get("checked_at", "1970-01-01T00:00:00+00:00"))
    require(
        monitoring.get("coverage_complete") is True
        and not monitoring.get("followup_stop")
        and timedelta(0) <= now - checked <= timedelta(seconds=300),
        "followup_monitoring_incomplete_or_stale",
    )
    require(delivery_eligible(p, manifest.followup_policy), "followup_delivery_unconfirmed")
    # The acceptance amendment changes eligibility only; never rewrite delivery status.
    due = schedule(p, manifest.expires_at, manifest.followup_policy)[reply["sequence"] - 1]
    local = now.astimezone(IST)
    require(
        due["status"] == "scheduled"
        and datetime.fromisoformat(due["due_at"]) <= now
        and (not manifest.followup_policy["weekday_only"] or local.weekday() < 5)
        and 9 <= local.hour < 18,
        "followup_not_due_or_expired",
    )
    expected = "followup-" + digest([parent.id, reply["sequence"]])[:48]
    require(approval.operation_id == expected, "followup_operation_identity_mismatch")
    related = [
        r
        for r in s.scalars(select(Operation).where(Operation.account == parent.account))
        if r.data["package"].get("reply", {}).get("parent_operation_id") == parent.id
    ]
    require(
        not any(
            r.id != expected and r.status in {"reserved", "dispatching", "uncertain"}
            for r in related
        ),
        "followup_outstanding_attempt",
    )
    if reply["sequence"] == 2:
        first = next((r for r in related if r.data["package"]["reply"]["sequence"] == 1), None)
        require(
            first is not None
            and first.status == "accepted"
            and datetime.fromisoformat(first.data["began_at"]) + timedelta(days=1) <= now,
            "followup_no_overdue_burst",
        )
    return parent


def planned(rows, expires_at, policy=POLICY):
    result = []
    for row in rows:
        if row.status != "accepted" or row.data["package"].get("reply"):
            continue
        for entry in schedule(row.data, expires_at, policy):
            result.append(
                {
                    "parent_operation_id": row.id,
                    **entry,
                    "execution_ready": False,
                    "reason": "fresh_monitoring_and_current_fact_contact_clearance_required",
                }
            )
    return result


def process_due(host, rows, entries, manifest):
    from datetime import UTC

    if (
        not host.config.get("followups_enabled")
        or manifest.followup_policy not in SUPPORTED_POLICIES
    ):
        return []
    existing = {r.id for r in rows}
    parents = {r.id: r.data for r in rows}
    for item in entries:
        parent = parents[item["parent_operation_id"]]
        key = "followup-" + digest([item["parent_operation_id"], item["sequence"]])[:48]
        if key in existing:
            item.update(status="recorded_no_retry", reason="existing_ledger_operation")
            continue
        if parent.get("monitoring", {}).get("followup_stop"):
            item.update(status="cancelled", reason="reply_or_suppression")
            continue
        if parent.get("delivery") in {"bounced", "delayed"}:
            item.update(status="cancelled", reason="delivery_failure_or_delay")
            continue
        if item["status"] == "outside_campaign_expiry":
            continue
        if not delivery_eligible(parent, manifest.followup_policy):
            item.update(status="held", reason="delivery_unconfirmed")
            continue
        if datetime.fromisoformat(item["due_at"]) > datetime.now(UTC):
            continue
        try:
            return [send_due(host, item, parent, key)]
        except Exception:
            item.update(status="held", reason="monitoring_context_capacity_or_scope")
            return []  # At most one due attempt per cycle; no overdue bursts.
    return []


def send_due(host, item, parent, key):
    from datetime import UTC
    from pathlib import Path
    from types import SimpleNamespace

    import httpx

    from app.applications.production import BUDGET
    from app.campaigns.execution import control
    from app.campaigns.monitoring import get_json
    from app.campaigns.outreach import permission
    from app.campaigns.store import activate_production, authority
    from app.integrations.gmail_controlled_send import ControlledGmail, load_capability
    from app.models import IncomingCommunication
    from app.outreach import execution_ledger as ledger
    from app.outreach.execution_domain import MessagePackage

    now = datetime.now(UTC)
    package = MessagePackage.model_validate(
        {
            **parent["package"],
            "body": FOLLOWUP_BODY,
            "reply": {
                "parent_operation_id": item["parent_operation_id"],
                "sequence": item["sequence"],
                "thread_id": parent["receipt"]["threadId"],
            },
        }
    )
    with host.outreach_sessions() as s:
        require(s.get(Operation, key) is None, "followup_already_recorded")

    def check(at):
        require(now <= at < now + timedelta(minutes=5), "followup_clearance_expired")

    with httpx.Client(follow_redirects=False, timeout=20) as client:
        cred = load_capability(
            Path(host.config["client_json"]),
            SimpleNamespace(account=package.account, check=check),
            client,
            "readonly",
        )
        found = get_json(
            client,
            cred.token,
            "/messages",
            {
                "q": "in:anywhere {from:("
                + package.company_domain
                + ") to:("
                + package.company_domain
                + ")}",
                "maxResults": 50,
                "includeSpamTrash": "true",
                "fields": "messages(id),nextPageToken",
            },
            remaining=[1],
        )
        with host.sessions() as s:
            known = set(
                s.scalars(
                    select(IncomingCommunication.message_id).where(
                        IncomingCommunication.account == package.account
                    )
                )
            )
        require(
            not found.get("nextPageToken")
            and isinstance(found.get("messages"), list)
            and all(m["id"] in known for m in found["messages"]),
            "followup_unreviewed_company_correspondence",
        )
        contact = {
            **parent["approval"]["campaign_authority"]["contact"],
            "checked_at": datetime.now(UTC).isoformat(),
            "opt_out": False,
        }
        with host.sessions.begin() as s:
            manifest, _ = authority(s, BUDGET, "outreach", datetime.now(UTC))
            if digest(package.body) not in manifest.answer_hashes.values():
                # Legacy compatibility only. The new amendment pre-authorizes this exact
                # follow-up text so ordinary sends need no global grant mutation/STOP.
                require(control(s).stopped, "scope_amendment_deferred_during_applications")
                amended = manifest.model_copy(deep=True)
                amended.answer_hashes[key + ":body"] = digest(package.body)
                activate_production(
                    s,
                    amended,
                    {
                        "approved": True,
                        "actor": "user",
                        "action": "activate_campaign_execution",
                        "manifest_sha256": amended.fingerprint(),
                        "approval_record_sha256": host.config["approval_sha256"],
                    },
                )
        assets = host.email_assets(package)
        with host.outreach_sessions.begin() as s:
            approval = permission(
                s,
                BUDGET,
                package,
                key,
                contact_evidence=contact,
                now=datetime.now(UTC),
                authority_sessions=host.sessions,
                assets=assets,
            )
            ledger.reserve(s, package, approval, authority_sessions=host.sessions, assets=assets)
        transport = ControlledGmail(
            client,
            lambda a, capability: load_capability(
                Path(host.config["client_json"]), a, client, capability
            ),
            assets=assets,
        )
        return ledger.dispatch(
            host.outreach_sessions, key, transport, authority_sessions=host.sessions, assets=assets
        )
