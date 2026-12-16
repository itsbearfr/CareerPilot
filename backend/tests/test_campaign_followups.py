# ruff: noqa: F811
import base64
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from app.applications.domain import ApplicationError, digest
from app.campaigns.followups import ACCEPTANCE_POLICY, POLICY, schedule, validate_parent
from app.integrations.gmail_controlled_send import verify_sent
from app.outreach.execution_domain import mime
from test_controlled_outreach_executor import (
    db,  # noqa: F401
    package,
)


def test_original_package_hash_is_unchanged():
    p = package()
    assert "reply" not in p.model_dump(mode="json")
    assert p.fingerprint() == digest(p.model_dump(mode="json"))


def test_schedule_uses_original_day_and_fixed_expiry():
    start = datetime(2026, 12, 7, 12, 4, tzinfo=UTC)
    result = schedule({"began_at": start.isoformat()}, start + timedelta(days=7))
    assert result[0]["due_at"].startswith("2026-12-11T17:34")
    assert result[1]["due_at"].startswith("2026-12-16T17:34")
    assert result[1]["status"] == "outside_campaign_expiry"


def test_weekend_moves_to_next_weekday_not_previous():
    start = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    assert schedule({"began_at": start.isoformat()}, start + timedelta(days=7))[0][
        "due_at"
    ].startswith("2026-12-07")


def inputs():
    now = datetime(2026, 12, 11, 12, 10, tzinfo=UTC)
    p = package(reply={"parent_operation_id": "original", "sequence": 1, "thread_id": "thread"})
    parent = SimpleNamespace(
        id="original",
        status="accepted",
        account="hash",
        data={
            "package": package().model_dump(),
            "approval": {"campaign_id": "test"},
            "receipt": {"threadId": "thread"},
            "began_at": (now - timedelta(days=4)).isoformat(),
            "delivery": "delivered",
            "monitoring": {
                "checked_at": now.isoformat(),
                "coverage_complete": True,
                "followup_stop": False,
            },
        },
    )
    s = SimpleNamespace(get=lambda *a: parent, scalars=lambda *a: [])
    a = SimpleNamespace(operation_id="followup-" + digest(["original", 1])[:48])
    m = SimpleNamespace(
        followup_policy=POLICY, campaign_id="test", expires_at=now + timedelta(days=3)
    )
    return now, p, parent, s, a, m


def test_valid_thread_bound_followup_and_mime_readback():
    now, p, parent, s, a, m = inputs()
    assert validate_parent(s, p, a, now, m) is parent
    raw = mime(p, a.operation_id)
    resource = {
        "id": "reply1",
        "threadId": "thread",
        "labelIds": ["SENT"],
        "raw": base64.urlsafe_b64encode(raw).decode(),
    }
    assert verify_sent(resource, p, a.operation_id, "reply1")["acceptance_verified"]
    resource["threadId"] = "different"
    with pytest.raises(ValueError, match="mismatch"):
        verify_sent(resource, p, a.operation_id, "reply1")


@pytest.mark.parametrize(
    "change",
    [
        "uncertain",
        "unknown_delivery",
        "reply",
        "incomplete",
        "stale",
        "other_campaign",
        "wrong_recipient",
        "expired",
        "wrong_id",
    ],
)
def test_followup_fail_closed(change):
    now, p, parent, s, a, m = inputs()
    if change == "uncertain":
        parent.status = "uncertain"
    if change == "unknown_delivery":
        parent.data["delivery"] = "unknown"
    if change == "reply":
        parent.data["monitoring"]["followup_stop"] = True
    if change == "incomplete":
        parent.data["monitoring"]["coverage_complete"] = False
    if change == "stale":
        parent.data["monitoring"]["checked_at"] = (now - timedelta(minutes=6)).isoformat()
    if change == "other_campaign":
        m.campaign_id = "new"
    if change == "wrong_recipient":
        parent.data["package"]["recipient"] = "other@company.invalid"
    if change == "expired":
        m.expires_at = now - timedelta(minutes=1)
    if change == "wrong_id":
        a.operation_id = "different"
    with pytest.raises(ApplicationError):
        validate_parent(s, p, a, now, m)


def test_second_followup_requires_first_and_no_burst():
    now, p, parent, s, a, m = inputs()
    p.reply["sequence"] = 2
    now += timedelta(days=5)
    a.operation_id = "followup-" + digest(["original", 2])[:48]
    m.expires_at = now + timedelta(days=1)
    parent.data["monitoring"]["checked_at"] = now.isoformat()
    with pytest.raises(ApplicationError, match="burst"):
        validate_parent(s, p, a, now, m)


def test_explicit_acceptance_amendment_does_not_manufacture_delivery():
    now, p, parent, s, a, m = inputs()
    parent.data["delivery"] = "unknown"
    parent.data["receipt"].update(id="accepted1", acceptance_verified=True)
    with pytest.raises(ApplicationError, match="delivery_unconfirmed"):
        validate_parent(s, p, a, now, m)
    m.followup_policy = ACCEPTANCE_POLICY
    assert validate_parent(s, p, a, now, m) is parent
    assert parent.data["delivery"] == "unknown"


@pytest.mark.parametrize(
    "change",
    ["uncertain", "bounced", "delayed", "unverified_acceptance", "reply", "stale", "gap"],
)
def test_acceptance_policy_preserves_every_stopping_condition(change):
    now, p, parent, s, a, m = inputs()
    m.followup_policy = ACCEPTANCE_POLICY
    parent.data["delivery"] = "unknown"
    parent.data["receipt"].update(id="accepted1", acceptance_verified=True)
    if change == "uncertain":
        parent.status = "uncertain"
    elif change in {"bounced", "delayed"}:
        parent.data["delivery"] = change
    elif change == "unverified_acceptance":
        parent.data["receipt"]["acceptance_verified"] = False
    elif change == "reply":
        parent.data["monitoring"]["followup_stop"] = True
    elif change == "stale":
        parent.data["monitoring"]["checked_at"] = (now - timedelta(minutes=6)).isoformat()
    else:
        parent.data["monitoring"]["coverage_complete"] = False
    with pytest.raises(ApplicationError):
        validate_parent(s, p, a, now, m)


@pytest.mark.integration
@pytest.mark.parametrize("followup_policy", [POLICY, ACCEPTANCE_POLICY])
def test_child_send_reuses_ledger_capacity_and_never_replays(db, followup_policy):
    from app.campaigns.outreach import permission
    from app.campaigns.store import activate_local, authority
    from app.outreach import execution_ledger as ledger
    from app.outreach.execution_models import Operation
    from test_campaign_outreach import BUDGET, setup
    from test_controlled_outreach_executor import ACCOUNT, CUTOVER, NOW, Provider

    contacts = setup(db)
    contact = {**contacts[0], "source_evidence_sha256": "b" * 64}
    with db.begin() as s:
        m, _ = authority(s, BUDGET, "outreach", NOW)
        m.expires_at = NOW + timedelta(days=7)
        m.followup_policy = followup_policy
        m.verified_contact_hashes.append(
            digest(
                {
                    k: contact[k]
                    for k in (
                        "recipient",
                        "company_domain",
                        "professional",
                        "source_evidence_sha256",
                    )
                }
            )
        )
        activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
        ledger.set_stop(s, ACCOUNT, True, now=NOW)
        ledger.install_prospective_policy(
            s,
            ACCOUNT,
            {
                "scope": "careerpilot_prospective_only",
                "actor": "user",
                "legacy_external_unknown": True,
                "limit": 10,
                "approval_sha256": "a" * 64,
                "starts_at": NOW.isoformat(),
                "expires_at": m.expires_at.isoformat(),
            },
            now=NOW,
        )
        ledger.set_stop(
            s,
            ACCOUNT,
            False,
            expected_epoch=ledger.control(s, ACCOUNT).epoch,
            approval_hash=CUTOVER,
            now=NOW,
        )
        p = package(recipient=contact["recipient"], company_domain=contact["company_domain"])
        a = permission(s, BUDGET, p, "parent", contact_evidence=contact, now=NOW)
        ledger.reserve(s, p, a, NOW)
    provider = Provider()
    assert (
        ledger.dispatch(db, "parent", provider.adapter(), clock=lambda: NOW)["status"] == "accepted"
    )
    provider.client.close()
    later = NOW + timedelta(days=4)
    with db.begin() as s:
        parent = s.get(Operation, "parent")
        parent.data = {
            **parent.data,
            "delivery": "unknown" if followup_policy == ACCEPTANCE_POLICY else "delivered",
            "monitoring": {
                "checked_at": later.isoformat(),
                "coverage_complete": True,
                "followup_stop": False,
            },
        }
        child = package(
            recipient=contact["recipient"],
            company_domain=contact["company_domain"],
            reply={"parent_operation_id": "parent", "sequence": 1, "thread_id": "synthetic-thread"},
        )
        key = "followup-" + digest(["parent", 1])[:48]
        a = permission(
            s,
            BUDGET,
            child,
            key,
            contact_evidence={**contact, "checked_at": later.isoformat()},
            now=later,
        )
        ledger.reserve(s, child, a, later)
        assert ledger.usage(s, ACCOUNT, later.date().isoformat(), prospective=True) == 1
    provider = Provider()
    transport = provider.adapter()
    transport.clock = lambda: later
    assert ledger.dispatch(db, key, transport, clock=lambda: later)["status"] == "accepted"
    assert ledger.dispatch(db, key, transport, clock=lambda: later)["status"] == "accepted"
    assert provider.post_count() == 1
    with db() as s:
        assert ledger.usage(s, ACCOUNT, later.date().isoformat(), prospective=True) == 1
    provider.client.close()
