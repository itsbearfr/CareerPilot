"""Explicit daily authority, old-grant compatibility and shared prospective capacity."""

# ruff: noqa: F811
from copy import deepcopy
from datetime import timedelta

import pytest
from app.applications.domain import ApplicationError, digest
from app.campaigns.authorization import Manifest
from app.campaigns.followups import ACCEPTANCE_POLICY, DAILY_ACCEPTANCE_POLICY, schedule
from app.campaigns.outreach import permission
from app.campaigns.outreach_stages import set_operating_days, set_operator_ceiling
from app.campaigns.store import activate_local, authority
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_models import Operation
from test_campaign_authorization import objects
from test_campaign_outreach import BUDGET
from test_controlled_outreach_executor import ACCOUNT, CUTOVER, NOW, Provider, db, package  # noqa: F401
from test_outreach_stages import installed, monitor, operator_approval


def installed20(db):
    installed(db)
    with db.begin() as s:
        set_operator_ceiling(s, ACCOUNT, 20, operator_approval(s), monitoring=monitor(), now=NOW)


def days_approval(s):
    p = ledger.control(s, ACCOUNT).data["prospective_policy"]
    return dict(
        approved=True,
        actor="user",
        action="allow_outreach_every_day",
        weekday_only=False,
        limit=20,
        expires_at=p["expires_at"],
        account_sha256=ledger.account_key(ACCOUNT),
        previous_policy_sha256=digest(p),
        approval_sha256="f" * 64,
    )


def test_default_grant_hash_and_policy_are_unchanged():
    m, _ = objects(NOW)
    raw = m.model_dump(mode="json")
    assert "outreach_weekdays_only" not in raw
    assert Manifest.model_validate(raw).fingerprint() == digest(raw)
    raw["followup_policy"] = ACCEPTANCE_POLICY
    assert Manifest.model_validate(raw).outreach_weekdays_only is True
    with pytest.raises(ValueError, match="unsupported_followup_policy"):
        Manifest.model_validate({**raw, "followup_policy": DAILY_ACCEPTANCE_POLICY})
    assert Manifest.model_validate(
        {**raw, "outreach_weekdays_only": False, "followup_policy": DAILY_ACCEPTANCE_POLICY}
    ).fingerprint() != digest(raw)


def test_days_amendment_preserves_history_cap_expiry_and_stop(db):
    installed20(db)
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        before = deepcopy(c.data)
        original = deepcopy(s.get(Operation, "healthy-initial").data)
        approval = days_approval(s)
        receipt = set_operating_days(s, ACCOUNT, approval, monitoring=monitor(), now=NOW)
        assert not receipt["automatic_stage_health_cleared"] and c.stopped
        assert ledger.accounting(s, ACCOUNT, NOW)["weekday_only"] is False
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 20
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat(), prospective=True) == 1
        assert s.get(Operation, "healthy-initial").data == original
        for key in ("baseline", "optouts", "stage_history", "cutover_approval"):
            assert c.data[key] == before[key]
        assert c.data["prospective_policy"] == {
            **before["prospective_policy"],
            "weekday_only": False,
        }
        assert set_operating_days(s, ACCOUNT, approval, monitoring=monitor(), now=NOW)["replayed"]
        assert len(c.data["operating_days_history"]) == 1


@pytest.mark.parametrize(
    "change",
    [
        dict(approved=False),
        dict(limit=30),
        dict(weekday_only=True),
        dict(previous_policy_sha256="0" * 64),
        dict(expires_at="later"),
    ],
)
def test_days_amendment_requires_exact_authority(db, change):
    installed20(db)
    with pytest.raises(CommunicationError), db.begin() as s:
        set_operating_days(
            s, ACCOUNT, {**days_approval(s), **change}, monitoring=monitor(), now=NOW
        )


@pytest.mark.parametrize("guard", ["stop", "monitor", "uncertain", "expired", "bounce"])
def test_days_amendment_does_not_override_safety(db, guard):
    installed20(db)
    with db.begin() as s:
        approval = days_approval(s)
        if guard == "stop":
            c = ledger.control(s, ACCOUNT)
            ledger.set_stop(
                s, ACCOUNT, False, expected_epoch=c.epoch, approval_hash=CUTOVER, now=NOW
            )
        if guard in {"uncertain", "bounce"}:
            r = s.get(Operation, "healthy-initial")
            if guard == "uncertain":
                r.status = "uncertain"
            else:
                r.data = {**r.data, "delivery": "bounced"}
    with pytest.raises(CommunicationError), db.begin() as s:
        set_operating_days(
            s,
            ACCOUNT,
            approval,
            monitoring=monitor(NOW - timedelta(hours=1)) if guard == "monitor" else monitor(),
            now=NOW + timedelta(days=8) if guard == "expired" else NOW,
        )


def test_weekend_needs_both_ledgers_and_caps_pending_attempts(db, monkeypatch):
    installed20(db)
    weekend = NOW + timedelta(days=2)  # Saturday, 09:30 IST.
    contacts = [
        dict(
            recipient=f"jobs@new{i}.invalid",
            company_domain=f"new{i}.invalid",
            professional=True,
            opt_out=False,
            checked_at=weekend.isoformat(),
        )
        for i in range(21)
    ]
    with db.begin() as s:
        m, _ = authority(s, BUDGET, "outreach", NOW)
        m.outreach_limit = 20
        m.outreach_weekdays_only = False
        m.expires_at = NOW + timedelta(days=6)
        m.verified_contact_hashes = [digest(c) for c in contacts]
        activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
    p = package(recipient=contacts[0]["recipient"], company_domain=contacts[0]["company_domain"])
    with pytest.raises(ApplicationError, match="weekday"), db.begin() as s:
        permission(s, BUDGET, p, "weekend-initial", contact_evidence=contacts[0], now=weekend)
    with db.begin() as s:
        set_operating_days(s, ACCOUNT, days_approval(s), monitoring=monitor(), now=NOW)
        c = ledger.control(s, ACCOUNT)
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=c.epoch, approval_hash=CUTOVER, now=NOW)
    for i, contact in enumerate(contacts[:20]):
        p = package(recipient=contact["recipient"], company_domain=contact["company_domain"])
        with db.begin() as s:
            a = permission(s, BUDGET, p, f"weekend-{i}", contact_evidence=contact, now=weekend)
            ledger.reserve(s, p, a, weekend)
    with db() as s:
        assert ledger.usage(s, ACCOUNT, weekend.date().isoformat(), prospective=True) == 20
    contact = contacts[-1]
    with pytest.raises(CommunicationError, match="capacity"), db.begin() as s:
        p = package(recipient=contact["recipient"], company_domain=contact["company_domain"])
        a = permission(s, BUDGET, p, "weekend-21", contact_evidence=contact, now=weekend)
        ledger.reserve(s, p, a, weekend)
    import test_controlled_outreach_executor as synthetic

    monkeypatch.setattr(synthetic, "NOW", weekend)
    provider = Provider()
    assert (
        ledger.dispatch(db, "weekend-0", provider.adapter(), clock=lambda: weekend)["status"]
        == "accepted"
    )
    assert (
        ledger.dispatch(db, "weekend-0", provider.adapter(), clock=lambda: weekend)["status"]
        == "accepted"
    )
    assert provider.post_count() == 1
    provider.client.close()
    with db() as s:
        assert (
            ledger.usage(
                s, ACCOUNT, (weekend + timedelta(days=1)).date().isoformat(), prospective=True
            )
            == 19
        )


def test_daily_followups_keep_original_cadence_hours_and_expiry():
    parent = {"began_at": (NOW - timedelta(days=2)).isoformat()}  # Tuesday -> Saturday +4.
    expiry = NOW + timedelta(days=6)
    daily = schedule(parent, expiry, DAILY_ACCEPTANCE_POLICY)
    weekly = schedule(parent, expiry, ACCEPTANCE_POLICY)
    assert daily[0]["due_at"].startswith("2026-12-05T09:30")
    assert weekly[0]["due_at"].startswith("2026-12-07T09:30")
    assert daily[1]["status"] == "outside_campaign_expiry"
