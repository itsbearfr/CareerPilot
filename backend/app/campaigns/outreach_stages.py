"""Audited prospective ceiling increases; never release STOP or erase consumed slots."""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.outreach import execution_ledger as ledger
from app.outreach.execution_domain import IST, require, sha
from app.outreach.execution_models import Operation

STAGES = {10: 15, 15: 20, 20: 30}


def adjust(host, monitoring, *, now):
    """Run under the existing hourly lock. An interrupted amendment leaves STOP on."""
    from app.applications.production import BUDGET
    from app.campaigns.execution import control as application_control
    from app.campaigns.store import activate_production, authority
    from app.repositories.planning import state

    account = host.config["outreach_package"]["account"]
    approval = host.config["staged_outreach_approval_sha256"]
    with host.sessions() as s:
        manifest, _ = authority(s, BUDGET, "outreach", now)
        if not application_control(s).stopped:
            return {"status": "scope_amendment_deferred_while_browser_active"}
        candidates = state(s).data.get("outreach_candidates", [])
    with host.outreach_sessions() as s:
        rows = list(s.scalars(select(Operation)))
        recorded = {r.id for r in rows}
        current = ledger.accounting(s, account, now)["limit"]
        ceiling = (
            ledger.control(s, account)
            .data.get("prospective_policy", {})
            .get("operator_ceiling", 30)
        )
        if ledger.control(s, account).stopped:
            return {"status": "stop_preserved"}
    available = sum(
        item["operation_id"] not in recorded
        and timedelta(0)
        <= now - datetime.fromisoformat(item.get("source_observed_at", "1970-01-01T00:00:00+00:00"))
        < timedelta(days=1)
        for item in candidates
    )
    with host.outreach_sessions.begin() as s:
        health = record_health(s, account, monitoring, available, now=now)
    target = STAGES.get(current)
    if target is not None and target > ceiling:
        return {"status": "operator_ceiling_reached", "limit": current, "health": health}
    if target is None:
        return {"status": "maximum_stage", "limit": current, "health": health}
    # Stage eligibility and STOP transition commit together. On failed preconditions the
    # transaction rolls back, preserving the previously authorized operating stage.
    with host.outreach_sessions.begin() as s:
        c = ledger.control(s, account)
        require(not c.stopped, "stop_preserved")
        ledger.set_stop(s, account, True, now=now)
        receipt = advance(
            s,
            account,
            target,
            approval,
            now=now,
            monitoring=monitoring,
            verified_available=available,
        )
        epoch = c.epoch
    with host.sessions.begin() as s:
        manifest, _ = authority(s, BUDGET, "outreach", now)
        amended = manifest.model_copy(update={"outreach_limit": target})
        activate_production(
            s,
            amended,
            {
                "approved": True,
                "actor": "user",
                "action": "activate_campaign_execution",
                "manifest_sha256": amended.fingerprint(),
                "approval_record_sha256": approval,
            },
            now=now,
        )
        row = state(s)
        row.data = {
            **row.data,
            "campaign_runtime": {
                **row.data.get("campaign_runtime", {}),
                "manifest_sha256": amended.fingerprint(),
            },
        }
        row.version += 1
    with host.outreach_sessions.begin() as s:
        ledger.set_stop(s, account, False, expected_epoch=epoch, approval_hash=approval, now=now)
    return {"status": "advanced", **receipt, "health": health}


def record_health(s, account, monitoring, verified_available, *, now, provider_warning=False):
    ledger.lock(s)
    c = ledger.control(s, account)
    p = c.data.get("prospective_policy", {})
    observed = datetime.fromisoformat(monitoring.get("at", "1970-01-01T00:00:00+00:00"))
    rows = list(s.scalars(select(Operation).where(Operation.account == c.account)))
    day = now.astimezone(IST).date().isoformat()
    problem = (
        provider_warning
        or monitoring.get("status") != "complete"
        or monitoring.get("coverage_gaps") != 0
        or not timedelta(0) <= now - observed <= timedelta(minutes=15)
        or any(
            r.status in {"reserved", "dispatching", "uncertain"}
            or r.data.get("delivery") in {"bounced", "delayed"}
            for r in rows
        )
    )
    healthy = (
        now.astimezone(IST).weekday() < 5
        and not c.stopped
        and not provider_warning
        and monitoring.get("status") == "complete"
        and monitoring.get("coverage_gaps") == 0
        and timedelta(0) <= now - observed <= timedelta(minutes=15)
        and any(r.status == "accepted" and r.data.get("accepted_day") == day for r in rows)
        and not any(
            r.status in {"reserved", "dispatching", "uncertain"}
            or r.data.get("delivery") in {"bounced", "delayed"}
            for r in rows
        )
    )
    receipt = {
        "day": day,
        "limit": p.get("limit", 10),
        "healthy": bool(healthy),
        "at": now.isoformat(),
        "verified_available": verified_available,
        "provider_warning": provider_warning,
        "blocking_problem": bool(problem),
    }
    old = c.data.get("stage_health", {})
    # A later failure on a day vetoes its earlier healthy snapshot.
    previous = old.get(day)
    if previous and previous.get("blocking_problem") is True:
        receipt["healthy"] = False
        receipt["blocking_problem"] = True
    c.data = {**c.data, "stage_health": {**old, day: receipt}}
    return receipt


def advance(
    s,
    account,
    target,
    approval_sha256,
    *,
    now,
    monitoring,
    verified_available,
    provider_warning=False,
):
    ledger.lock(s)
    c = ledger.control(s, account)
    require(c.stopped, "stop_required_for_stage_amendment")
    current = ledger.accounting(s, account, now)
    old = c.data["prospective_policy"]
    require(target <= old.get("operator_ceiling", 30), "operator_ceiling_prevents_increase")
    require(STAGES.get(current["limit"]) == target, "stages_must_advance_sequentially")
    require(
        len(approval_sha256) == 64 and all(x in "0123456789abcdef" for x in approval_sha256),
        "explicit_staged_approval_required",
    )
    observed = datetime.fromisoformat(monitoring.get("at", "1970-01-01T00:00:00+00:00"))
    require(
        monitoring.get("status") == "complete"
        and monitoring.get("coverage_gaps") == 0
        and timedelta(0) <= now - observed <= timedelta(minutes=15)
        and not provider_warning
        and verified_available > 0,
        "current_sending_health_required",
    )
    rows = list(s.scalars(select(Operation).where(Operation.account == c.account)))
    require(
        not any(
            r.status in {"reserved", "dispatching", "uncertain"}
            or r.data.get("delivery") in {"bounced", "delayed"}
            for r in rows
        ),
        "outstanding_or_delivery_problem_blocks_increase",
    )
    day = now.astimezone(IST).date().isoformat()
    require(now.astimezone(IST).weekday() < 5, "outreach_weekday_required")
    if target > 15:
        require(
            any(
                h.get("healthy") is True and h["limit"] == current["limit"] and h["day"] < day
                for h in c.data.get("stage_health", {}).values()
            ),
            "healthy_preceding_operating_weekday_required",
        )
    else:
        require(any(r.status == "accepted" for r in rows), "preceding_stage_success_required")
    event = {
        "limit": target,
        "previous_limit": current["limit"],
        "at": now.isoformat(),
        "approval_sha256": approval_sha256,
        "health_sha256": sha(str(monitoring).encode()),
    }
    c.data = {
        **c.data,
        "prospective_policy": {**old, "limit": target},
        "stage_history": [*c.data.get("stage_history", []), event],
    }
    c.epoch += 1
    ledger.event(s, account, "outreach_stage_advanced", event, now=now)
    return event


def set_operator_ceiling(s, account, target, approval, *, monitoring, now):
    """Explicit human ceiling amendment, never evidence of automatic-stage recovery.

    Operator-only: the caller holds the hourly lock and fences the canonical grant.
    Existing consumption, expiry, historical health and suppression remain untouched.
    A stopped channel is required; this function cannot resume it or send anything.
    """
    from app.applications.domain import digest

    ledger.lock(s)
    c = ledger.control(s, account)
    require(c.stopped, "stop_required_for_ceiling_amendment")
    current = ledger.accounting(s, account, now)
    old = c.data["prospective_policy"]
    require(
        type(target) is int
        and target in {10, 15, 20, 30}
        and approval.get("approved") is True
        and approval.get("actor") == "user"
        and approval.get("action") == "set_outreach_weekday_ceiling"
        and approval.get("limit") == target
        and approval.get("expires_at") == old["expires_at"]
        and approval.get("account_sha256") == ledger.account_key(account)
        and isinstance(approval.get("approval_sha256"), str)
        and len(approval["approval_sha256"]) == 64
        and all(x in "0123456789abcdef" for x in approval["approval_sha256"]),
        "explicit_exact_ceiling_approval_required",
    )
    history = c.data.get("stage_history", [])
    if history and history[-1].get("operator_approval") == approval:
        require(current["limit"] == target, "ceiling_replay_conflict")
        return {**history[-1], "replayed": True}
    require(approval.get("previous_policy_sha256") == digest(old), "ceiling_policy_changed")
    observed = datetime.fromisoformat(monitoring.get("at", "1970-01-01T00:00:00+00:00"))
    require(
        monitoring.get("status") == "complete"
        and monitoring.get("coverage_gaps") == 0
        and timedelta(0) <= now - observed <= timedelta(minutes=15),
        "current_monitoring_required_for_ceiling_change",
    )
    rows = list(s.scalars(select(Operation).where(Operation.account == c.account)))
    require(
        not any(
            r.status in {"reserved", "dispatching", "uncertain"}
            or r.data.get("delivery") == "delayed"
            for r in rows
        ),
        "unresolved_dispatch_or_delivery_blocks_ceiling_change",
    )
    require(
        all(
            r.status == "accepted" and r.data.get("monitoring", {}).get("followup_stop") is True
            for r in rows
            if r.data.get("delivery") == "bounced"
        ),
        "bounce_suppression_must_remain_active",
    )
    receipt = {
        "limit": target,
        "previous_limit": current["limit"],
        "at": now.isoformat(),
        "approval_sha256": approval["approval_sha256"],
        "operator_approval": approval,
        "kind": "explicit_user_ceiling",
        "automatic_stage_health_cleared": False,
        "monitoring_sha256": digest(monitoring),
        "consumption_preserved": True,
    }
    c.data = {
        **c.data,
        "prospective_policy": {**old, "limit": target, "operator_ceiling": target},
        "stage_history": [*history, receipt],
    }
    c.epoch += 1
    ledger.event(s, account, "outreach_operator_ceiling_amended", receipt, now=now)
    return receipt


def set_operating_days(s, account, approval, *, monitoring, now):
    """Operator-only all-days amendment. Does not resume, renew or reset capacity."""
    from app.applications.domain import digest

    ledger.lock(s)
    c = ledger.control(s, account)
    require(c.stopped, "stop_required_for_days_amendment")
    current = ledger.accounting(s, account, now)
    old = c.data["prospective_policy"]
    require(
        approval.get("approved") is True
        and approval.get("actor") == "user"
        and approval.get("action") == "allow_outreach_every_day"
        and approval.get("weekday_only") is False
        and approval.get("limit") == current["limit"] == 20
        and old.get("operator_ceiling") == 20
        and approval.get("expires_at") == old["expires_at"]
        and approval.get("account_sha256") == ledger.account_key(account)
        and isinstance(approval.get("approval_sha256"), str)
        and len(approval["approval_sha256"]) == 64
        and all(x in "0123456789abcdef" for x in approval["approval_sha256"]),
        "explicit_exact_days_approval_required",
    )
    history = c.data.get("operating_days_history", [])
    if history and history[-1].get("operator_approval") == approval:
        require(old.get("weekday_only") is False, "days_replay_conflict")
        return {**history[-1], "replayed": True}
    require(approval.get("previous_policy_sha256") == digest(old), "days_policy_changed")
    observed = datetime.fromisoformat(monitoring.get("at", "1970-01-01T00:00:00+00:00"))
    require(
        monitoring.get("status") == "complete"
        and monitoring.get("coverage_gaps") == 0
        and timedelta(0) <= now - observed <= timedelta(minutes=15),
        "current_monitoring_required_for_days_change",
    )
    rows = list(s.scalars(select(Operation).where(Operation.account == c.account)))
    require(
        not any(
            r.status in {"reserved", "dispatching", "uncertain"}
            or r.data.get("delivery") == "delayed"
            for r in rows
        ),
        "unresolved_dispatch_or_delivery_blocks_days_change",
    )
    require(
        all(
            r.status == "accepted" and r.data.get("monitoring", {}).get("followup_stop") is True
            for r in rows
            if r.data.get("delivery") == "bounced"
        ),
        "bounce_suppression_must_remain_active",
    )
    receipt = {
        "at": now.isoformat(),
        "operator_approval": approval,
        "previous_policy_sha256": digest(old),
        "weekday_only": False,
        "limit": current["limit"],
        "consumption_preserved": True,
        "monitoring_sha256": digest(monitoring),
        "automatic_stage_health_cleared": False,
    }
    c.data = {
        **c.data,
        "prospective_policy": {**old, "weekday_only": False},
        "operating_days_history": [*history, receipt],
    }
    c.epoch += 1
    ledger.event(s, account, "outreach_operating_days_amended", receipt, now=now)
    return receipt
