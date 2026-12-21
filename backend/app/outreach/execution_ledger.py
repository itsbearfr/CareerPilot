"""Transactional attended pilot. A committed dispatch intent is NEVER auto-replayed."""

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, select, text

from app.applications.domain import digest
from app.outreach.execution_domain import (
    IST,
    Baseline,
    LegacyAttempt,
    MessagePackage,
    SendApproval,
    mime,
    require,
    utcnow,
)
from app.outreach.execution_models import Audit, Control, Legacy, Operation


def isolated(session):
    url = session.get_bind().url
    require(
        url.get_backend_name() == "postgresql"
        and url.host in {"localhost", "127.0.0.1"}
        and url.database in {"careerpilot_test", "careerpilot_outreach_pilot"},
        "dedicated_outreach_database_required",
    )


def lock(session):
    isolated(session)
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('outreach-executor',0))"))


def account_key(account):
    return digest(account.casefold())


def event(s, account, kind, details, operation_id=None, now=None):
    s.add(
        Audit(
            id=str(uuid4()),
            account=account_key(account),
            operation_id=operation_id,
            data={"kind": kind, "at": (now or utcnow()).isoformat(), **details},
        )
    )


def control(s, account):
    row = s.get(Control, account_key(account))
    require(row is not None, "control_not_initialized")
    return row


def baseline(s, value: Baseline, now=None):
    """Trusted operator evidence only; records unknowns without inventing zero capacity."""
    lock(s)
    row = s.get(Control, account_key(value.account))
    if row is None:
        row = Control(
            account=account_key(value.account),
            epoch=0,
            stopped=True,
            data={"baseline": value.model_dump(mode="json"), "optouts": []},
        )
        s.add(row)
    else:
        require(row.stopped, "stop_before_replacing_baseline")
        row.epoch += 1
        row.data = {**row.data, "baseline": value.model_dump(mode="json")}
    event(s, value.account, "baseline_recorded", {"baseline_hash": value.fingerprint()}, now=now)


def set_stop(s, account, stopped=True, *, expected_epoch=None, approval_hash=None, now=None):
    lock(s)
    row = control(s, account)
    if not stopped:
        require(expected_epoch == row.epoch, "control_epoch_conflict")
        require(
            isinstance(approval_hash, str)
            and len(approval_hash) == 64
            and all(c in "0123456789abcdef" for c in approval_hash),
            "cutover_approval_required",
        )
        accounting(s, account, now or utcnow())
    row.epoch += 1
    row.stopped = stopped
    row.data = {**row.data, "cutover_approval": None if stopped else approval_hash}
    event(s, account, "stop" if stopped else "armed", {"epoch": row.epoch}, now=now)
    return row.epoch


def opt_out(s, account, recipient, now=None):
    lock(s)
    row = control(s, account)
    key = digest(recipient.casefold())
    row.data = {**row.data, "optouts": sorted(set(row.data["optouts"]) | {key})}
    event(s, account, "opt_out", {"recipient_key": key}, now=now)


def contact_hold(s, account, company_domain, recipient, reason, evidence_hash, now=None):
    """Non-sending contact exclusion: a draft is not a send or a budget reservation."""
    lock(s)
    row = control(s, account)
    require(row.stopped, "stop_before_contact_hold")
    require(reason in {"existing_draft", "prior_contact", "candidate_fee"}, "invalid_contact_hold")
    require(
        isinstance(evidence_hash, str)
        and len(evidence_hash) == 64
        and all(c in "0123456789abcdef" for c in evidence_hash),
        "contact_evidence_required",
    )
    require(
        recipient.rsplit("@", 1)[-1].casefold() == company_domain.casefold(),
        "contact_domain_mismatch",
    )
    hold = {
        "company_key": digest(company_domain.casefold()),
        "recipient_key": digest(recipient.casefold()),
        "reason": reason,
        "evidence_hash": evidence_hash,
    }
    holds = row.data.get("contact_holds", [])
    if hold not in holds:
        row.data = {**row.data, "contact_holds": [*holds, hold]}
        event(s, account, "contact_hold", hold, now=now)


def contact_blocked(c, package):
    return any(
        h["company_key"] == digest(package.company_domain.casefold())
        or h["recipient_key"] == digest(package.recipient.casefold())
        for h in c.data.get("contact_holds", [])
    )


def import_legacy(s, attempt: LegacyAttempt, *, manual_resolution=False, now=None):
    lock(s)
    require(control(s, attempt.account).stopped, "stop_before_legacy_reconciliation")
    key = digest([attempt.account.casefold(), attempt.identity])
    data = attempt.model_dump(mode="json")
    old = s.get(Legacy, key)
    provider = (
        digest([attempt.account.casefold(), attempt.message_id]) if attempt.message_id else None
    )
    if old:
        if old.data == data or (
            old.data.get("delivery_observations")
            and all(old.data.get(k) == value for k, value in data.items() if k != "delivery")
        ):
            # A replay of the original acceptance cannot overwrite newer delivery evidence.
            # Delivery changes use legacy_delivery, not acceptance re-import.
            return key
        require(
            manual_resolution
            and old.data["state"] in {"pending", "uncertain"}
            and attempt.state in {"accepted", "cancelled"}
            and all(
                old.data[k] == data[k]
                for k in ["account", "recipient", "company_domain", "original_day", "identity"]
            ),
            "legacy_conflict_requires_manual_evidence",
        )
        old.data, old.provider_key = data, provider
    else:
        s.add(
            Legacy(id=key, account=account_key(attempt.account), provider_key=provider, data=data)
        )
    event(
        s,
        attempt.account,
        "legacy_reconciled",
        {"identity_hash": key, "evidence": attempt.evidence_sha256, "state": attempt.state},
        now=now,
    )
    s.flush()  # Database provider identity uniqueness also guards concurrent import.
    return key


def legacy_delivery(s, account, identity, state, evidence_hash, now=None):
    """Record delivery independently; never refund or reopen an accepted legacy send."""
    lock(s)
    require(control(s, account).stopped, "stop_before_legacy_reconciliation")
    key = digest([account.casefold(), identity])
    row = s.get(Legacy, key)
    require(row is not None and row.data["state"] == "accepted", "acceptance_required")
    require(state in {"delayed", "delivered", "bounced", "replied"}, "invalid_delivery_state")
    require(
        isinstance(evidence_hash, str)
        and len(evidence_hash) == 64
        and all(c in "0123456789abcdef" for c in evidence_hash),
        "delivery_evidence_required",
    )
    observations = row.data.get("delivery_observations", [])
    observation = {"state": state, "evidence_hash": evidence_hash}
    if observation in observations:
        return {"legacy_key": key, "state": row.data["state"], "delivery": row.data["delivery"]}
    require(
        row.data["delivery"] in {"unknown", "delayed", state} or state == "replied",
        "delivery_terminal_conflict",
    )
    row.data = {
        **row.data,
        "delivery": state,
        "delivery_observations": [*observations, observation],
    }
    event(s, account, "legacy_delivery_observed", {"identity_hash": key, **observation}, now=now)
    return {"legacy_key": key, "state": "accepted", "delivery": state}


def usage(s, account, day, *, prospective=False):
    isolated(s)
    count = 0
    for row in s.scalars(select(Legacy).where(Legacy.account == account_key(account))):
        d = row.data
        count += d["state"] in {"pending", "uncertain"} or (
            not prospective
            and d["state"] == "accepted"
            and day in {d["original_day"], d["accepted_day"]}
        )
    for row in s.scalars(select(Operation).where(Operation.account == account_key(account))):
        d = row.data
        count += row.status in {"reserved", "dispatching", "uncertain"} or (
            row.status == "accepted" and day in {d["day"], d.get("accepted_day")}
        )
    return count


def install_prospective_policy(s, account, policy, now=None):
    """Explicit user cutover policy; never overwrites the unknown historical baseline."""
    now = now or utcnow()
    lock(s)
    c = control(s, account)
    require(c.stopped, "stop_required_for_policy_installation")
    require(
        policy.get("scope") == "careerpilot_prospective_only"
        and policy.get("actor") == "user"
        and policy.get("legacy_external_unknown") is True
        and policy.get("limit") == 10
        and len(policy.get("approval_sha256", "")) == 64,
        "explicit_prospective_outreach_policy_required",
    )
    start, expiry = (
        datetime.fromisoformat(policy["starts_at"]),
        datetime.fromisoformat(policy["expires_at"]),
    )
    require(
        start.tzinfo is not None
        and expiry.tzinfo is not None
        and start <= now < expiry
        and expiry - start <= timedelta(days=7),
        "prospective_policy_window_invalid",
    )
    # Existing CP operations remain counted across the boundary; a new policy cannot clear them.
    c.data = {**c.data, "prospective_policy": policy}
    c.epoch += 1
    event(
        s,
        account,
        "prospective_policy_installed",
        {
            "policy_sha256": digest(policy),
            "legacy_baseline_preserved": True,
            "global_capacity_known": False,
        },
        now=now,
    )


def extend_prospective_policy(
    s, account, *, expected_expiry, expires_at, approval_sha256, now=None
):
    """Explicit operator-only expiry extension; same ledger, scope, limits and start."""
    now = now or utcnow()
    lock(s)
    c = control(s, account)
    require(c.stopped, "stop_required_for_policy_extension")
    require(
        len(approval_sha256) == 64 and all(x in "0123456789abcdef" for x in approval_sha256),
        "explicit_renewal_approval_required",
    )
    p = c.data.get("prospective_policy", {})
    old = datetime.fromisoformat(p["expires_at"])
    history = c.data.get("renewal_history", [])
    replay = next((r for r in history if r["approval_sha256"] == approval_sha256), None)
    if replay:
        require(
            replay["expires_at"] == expires_at.isoformat()
            and replay["previous_expiry"] == expected_expiry.isoformat()
            and old == expires_at,
            "renewal_replay_conflict",
        )
        return replay
    require(old == expected_expiry, "renewal_expected_expiry_changed")
    start = datetime.fromisoformat(p["starts_at"])
    require(
        start <= now < old
        and expires_at - old == timedelta(days=14)
        and expires_at - start <= timedelta(days=31),
        "renewal_window_invalid",
    )
    require(
        p.get("scope") == "careerpilot_prospective_only"
        and p.get("legacy_external_unknown") is True,
        "renewal_scope_invalid",
    )
    receipt = {
        "approval_sha256": approval_sha256,
        "previous_expiry": old.isoformat(),
        "expires_at": expires_at.isoformat(),
        "at": now.isoformat(),
        "accounting_reset": False,
        "limit": p["limit"],
    }
    c.data = {
        **c.data,
        "prospective_policy": {**p, "expires_at": expires_at.isoformat()},
        "renewal_history": [*history, receipt],
    }
    c.epoch += 1
    event(s, account, "prospective_policy_extended", receipt, now=now)
    return receipt


def accounting(s, account, now):
    c = control(s, account)
    p = c.data.get("prospective_policy")
    if p:
        start, expiry = (
            datetime.fromisoformat(p["starts_at"]),
            datetime.fromisoformat(p["expires_at"]),
        )
        require(
            p.get("scope") == "careerpilot_prospective_only"
            and p.get("actor") == "user"
            and p.get("legacy_external_unknown") is True
            and p.get("limit") in {10, 15, 20, 30}
            and (
                p.get("limit") == 10
                or c.data.get("stage_history", [])[-1:]
                and c.data["stage_history"][-1]["limit"] == p["limit"]
            )
            and start <= now < expiry,
            "prospective_policy_expired_or_invalid",
        )
        return {
            "account": account,
            "day": now.astimezone(IST).date().isoformat(),
            "sha256": digest(p),
            "expires_at": expiry,
            "scope": p["scope"],
            "known_cp_additional": 0,
            "legacy_external_upper_bound": None,
            "limit": p["limit"],
            "weekday_only": p.get("weekday_only") is not False,
        }
    b = Baseline.model_validate(c.data["baseline"])
    b.check(now)
    return {
        "account": b.account,
        "day": b.day,
        "sha256": b.fingerprint(),
        "expires_at": b.expires_at,
        "scope": "legacy_global_baseline",
        "known_cp_additional": b.unenumerated_upper_bound,
        "legacy_external_upper_bound": b.unenumerated_upper_bound,
    }


def gates(s, package, approval, raw, now, authority_sessions=None, assets=None):
    lock(s)
    c = control(s, package.account)
    require(not c.stopped, "emergency_stop_active")
    if approval.campaign_authority is not None:
        from app.campaigns.outreach import revalidate

        revalidate(s, package, approval, now, authority_sessions, assets)
    approval.bind(package, raw, now)
    b = accounting(s, package.account, now)
    require(
        now.astimezone(IST).weekday() < 5 or b.get("weekday_only") is False,
        "outreach_weekday_required",
    )
    require(
        b["account"] == package.account
        and b["sha256"] == approval.baseline_sha256
        and c.data["cutover_approval"] == approval.cutover_approval_sha256,
        "baseline_or_cutover_binding_mismatch",
    )
    require(digest(package.recipient.casefold()) not in c.data["optouts"], "recipient_opted_out")
    require(not contact_blocked(c, package), "contact_on_hold")
    for old in s.scalars(select(Legacy).where(Legacy.account == account_key(package.account))):
        d = old.data
        require(
            d["state"] == "cancelled"
            or (
                d["recipient"].casefold() != package.recipient.casefold()
                and d["company_domain"].casefold() != package.company_domain
            ),
            "legacy_contact_conflict",
        )
    return c, b


def contact_keys(package):
    # Existing uniqueness domains include the sender. Follow-ups additionally
    # require the canonical parent and sequence in validate_parent.
    def key(value):
        parts = [package.account.casefold(), value]
        if package.reply:
            parts.append(package.reply)
        return digest(parts)

    return key(package.recipient.casefold()), key(package.company_domain)


def reserve(
    s,
    package: MessagePackage,
    approval: SendApproval,
    now=None,
    *,
    authority_sessions=None,
    assets=None,
    chat_binding=None,
):
    now = now or utcnow()
    raw = mime(package, approval.operation_id, assets)
    lock(s)
    old = s.get(Operation, approval.operation_id)
    binding = {
        "package": package.model_dump(mode="json"),
        "approval": approval.model_dump(mode="json"),
    }
    if old:
        require(all(old.data[k] == v for k, v in binding.items()), "operation_replay_conflict")
        return snapshot(old)
    c, b = gates(s, package, approval, raw, now, authority_sessions, assets)
    contact_key, company_key = contact_keys(package)
    limit = 10
    if approval.campaign_authority is None:
        require(s.scalar(select(Operation.id).limit(1)) is None, "single_pilot_slot_already_used")
    else:
        from app.campaigns.outreach import revalidate

        prior = s.scalar(
            select(Operation).where(
                Operation.account == account_key(package.account),
                or_(Operation.contact_key == contact_key, Operation.company_key == company_key),
            )
        )
        if prior:
            existing = prior.data["approval"]
            require(
                prior.data["package"] == binding["package"]
                and existing["campaign_id"] == approval.campaign_id
                and existing.get("campaign_authority") is not None,
                "campaign_contact_conflict",
            )
            # Never rebind or dispatch the original approval from a different trigger.
            return {**snapshot(prior), "replayed_without_dispatch": True}
        limit = min(
            b.get("limit", 10), revalidate(s, package, approval, now, authority_sessions, assets)
        )
    require(
        usage(
            s, package.account, b["day"], prospective=b["scope"] == "careerpilot_prospective_only"
        )
        + b["known_cp_additional"]
        + 1
        <= limit,
        "campaign_capacity_exhausted",
    )
    row = Operation(
        id=approval.operation_id,
        slot="first-outreach"
        if approval.campaign_authority is None
        else "campaign-" + digest([package.account, approval.operation_id])[:23],
        account=account_key(package.account),
        contact_key=contact_key,
        company_key=company_key,
        status="reserved",
        data={
            **binding,
            "chat_binding": chat_binding,
            "epoch": c.epoch,
            "day": b["day"],
            "budget_scope": b["scope"],
            "reserved_at": now.isoformat(),
            "lease_expires_at": min(approval.expires_at, now + timedelta(minutes=10)).isoformat(),
            "delivery": "unknown",
            "receipt": None,
        },
    )
    s.add(row)
    event(s, package.account, "reserved", {"package_hash": package.fingerprint()}, row.id, now)
    s.flush()
    return snapshot(row)


def snapshot(row):
    return {
        "operation_id": row.id,
        "status": row.status,
        "delivery": row.data["delivery"],
        "receipt": row.data.get("receipt"),
        "package_hash": row.data["approval"]["package_sha256"],
    }


def status(s, operation_id):
    isolated(s)
    row = s.get(Operation, operation_id)
    require(row is not None, "operation_not_found")
    return snapshot(row)


def check_dispatch(s, row, p, a, raw, now, authority_sessions, assets):
    require(
        row.data["package"] == p.model_dump(mode="json")
        and row.data["approval"] == a.model_dump(mode="json")
        and row.id == a.operation_id
        and row.account == account_key(p.account)
        and (row.contact_key, row.company_key) == contact_keys(p),
        "persisted_binding_changed",
    )
    require(mime(p, row.id, assets) == raw, "message_changed")
    c, b = gates(s, p, a, raw, now, authority_sessions, assets)
    require(c.epoch == row.data["epoch"], "stale_control_epoch")
    require(now < datetime.fromisoformat(row.data["lease_expires_at"]), "claim_lease_expired")
    limit = b.get("limit", 10)
    if a.campaign_authority is not None:
        from app.campaigns.outreach import revalidate

        limit = min(limit, revalidate(s, p, a, now, authority_sessions, assets))
    require(
        usage(s, p.account, b["day"], prospective=b["scope"] == "careerpilot_prospective_only")
        + b["known_cp_additional"]
        <= limit,
        "campaign_capacity_exhausted",
    )


def dispatch(
    sessions,
    operation_id,
    transport,
    *,
    clock=utcnow,
    authority_sessions=None,
    assets=None,
    verify_chat=None,
):
    # Only this explicit command can dispatch. No scheduler or recover method calls it.
    with sessions() as s:
        isolated(s)
        row = s.get(Operation, operation_id)
        require(row is not None, "operation_not_found")
        if row.status != "reserved":
            return snapshot(row)
        p = MessagePackage.model_validate(row.data["package"])
        a = SendApproval.model_validate(row.data["approval"])
        raw = mime(p, operation_id, assets)
        chat = row.data.get("chat_binding")
        if chat is not None:
            require(callable(verify_chat), "chat_revalidation_required")
            verify_chat(chat)
        gates(s, p, a, raw, clock(), authority_sessions, assets)
    # Refresh and independently verify account BEFORE irreversible intent.
    transport.prepare(a, p, raw)
    with sessions.begin() as s:
        lock(s)
        row = s.get(Operation, operation_id)
        if row.status != "reserved":
            return snapshot(row)
        require(row.data.get("chat_binding") == chat, "chat_command_changed")
        if chat is not None:
            verify_chat(chat)
        check_dispatch(s, row, p, a, raw, clock(), authority_sessions, assets)
        row.status = "dispatching"
        intent = str(uuid4())
        row.data = {**row.data, "began_at": clock().isoformat(), "dispatch_token": intent}
        event(s, p.account, "dispatch_intent_committed", {}, row.id, clock())
    receipt = None
    attempted = False
    try:
        # Refresh suppression and all other gates after the intent commit.
        # No database lock is held across a network call, so STOP remains available.
        with sessions.begin() as s:
            lock(s)
            current = s.get(Operation, operation_id)
            if current.status != "dispatching" or current.data.get("dispatch_token") != intent:
                return snapshot(current)
            require(current.data.get("chat_binding") == chat, "chat_command_changed")
            if chat is not None:
                verify_chat(chat)
            check_dispatch(s, current, p, a, raw, clock(), authority_sessions, assets)
        attempted = True
        receipt = transport.send(a, p, raw)
        proof = transport.verify(a, p, receipt)
        require(proof["package_sha256"] == p.fingerprint(), "acceptance_binding_mismatch")
    except Exception:
        with sessions.begin() as s:
            lock(s)
            current = s.get(Operation, operation_id)
            if current.status == "dispatching" and current.data.get("dispatch_token") == intent:
                current.status = "uncertain"
                current.data = {
                    **current.data,
                    "receipt": receipt,
                    "dispatch_evidence": "provider_outcome_unknown"
                    if attempted
                    else "stopped_before_send",
                }
                event(s, p.account, "acceptance_uncertain", {}, operation_id, clock())
            return snapshot(current)
    # Failure here leaves dispatching; recovery never sends again.
    with sessions.begin() as s:
        lock(s)
        current = s.get(Operation, operation_id)
        if current.status != "dispatching" or current.data.get("dispatch_token") != intent:
            return snapshot(current)
        current.status = "accepted"
        current.data = {
            **current.data,
            "receipt": proof,
            "accepted_day": clock().astimezone(IST).date().isoformat(),
        }
        event(
            s,
            p.account,
            "gmail_acceptance_verified",
            {"proof_hash": digest(proof)},
            operation_id,
            clock(),
        )
        return snapshot(current)


def recover(s, account, now=None):
    """Explicit operator recovery: also disarms; never requeues any operation."""
    lock(s)
    set_stop(s, account, now=now)
    for row in s.scalars(select(Operation).where(Operation.account == account_key(account))):
        if row.status == "dispatching":
            row.status = "uncertain"
            event(s, account, "recovered_uncertain", {}, row.id, now)


def reconcile(sessions, operation_id, transport, read_approval, *, clock=utcnow):
    with sessions() as s:
        isolated(s)
        row = s.get(Operation, operation_id)
        require(row is not None, "operation_not_found")
        if row.status == "accepted":
            return snapshot(row)
        require(row.status == "uncertain", "recover_before_manual_reconciliation")
        p = MessagePackage.model_validate(row.data["package"])
        require(read_approval.operation_id == operation_id, "reconciliation_operation_mismatch")
    # Only exact manually selected message ID. Missing/ambiguous search never means retry.
    proof = transport.reconcile(read_approval, p)
    require(
        proof["package_sha256"] == p.fingerprint() and proof["id"] == read_approval.message_id,
        "reconciliation_proof_mismatch",
    )
    with sessions.begin() as s:
        lock(s)
        row = s.get(Operation, operation_id)
        if row.status == "accepted":
            require(row.data["receipt"] == proof, "reconciliation_receipt_conflict")
            return snapshot(row)
        require(row.status == "uncertain", "reconciliation_state_conflict")
        row.status = "accepted"
        row.data = {
            **row.data,
            "receipt": proof,
            "accepted_day": clock().astimezone(IST).date().isoformat(),
        }
        event(
            s,
            p.account,
            "manual_acceptance_reconciled",
            {"proof_hash": digest(proof)},
            row.id,
            clock(),
        )
        return snapshot(row)


def delivery(s, operation_id, state, evidence_hash, now=None):
    lock(s)
    row = s.get(Operation, operation_id)
    require(row is not None and row.status == "accepted", "acceptance_required")
    require(state in {"delayed", "delivered", "bounced", "replied"}, "invalid_delivery_state")
    require(
        isinstance(evidence_hash, str) and len(evidence_hash) == 64, "delivery_evidence_required"
    )
    if row.data["delivery"] == state:
        return snapshot(row)
    require(
        row.data["delivery"] in {"unknown", "delayed"} or state == "replied",
        "delivery_terminal_conflict",
    )
    row.data = {**row.data, "delivery": state}
    event(
        s,
        row.data["package"]["account"],
        "delivery_observed",
        {"state": state, "evidence_hash": evidence_hash},
        row.id,
        now,
    )
    return snapshot(row)
