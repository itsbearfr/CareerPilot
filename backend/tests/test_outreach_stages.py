# ruff: noqa: F811
"""Ceilings increase only on audited health; consumption and unknowns survive."""

from datetime import timedelta

import pytest
from app.campaigns.outreach_stages import advance, record_health, set_operator_ceiling
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from test_campaign_outreach import request, setup
from test_controlled_outreach_executor import ACCOUNT, CUTOVER, NOW, Provider, db  # noqa: F401


def installed(sessions):
    contacts = setup(sessions)
    request(sessions, contacts[0], "healthy-initial")
    p = Provider()
    ledger.dispatch(sessions, "healthy-initial", p.adapter(), clock=lambda: NOW)
    with sessions.begin() as s:
        ledger.set_stop(s, ACCOUNT, True, now=NOW)
        ledger.install_prospective_policy(
            s,
            ACCOUNT,
            {
                "scope": "careerpilot_prospective_only",
                "actor": "user",
                "legacy_external_unknown": True,
                "limit": 10,
                "approval_sha256": CUTOVER,
                "starts_at": NOW.isoformat(),
                "expires_at": (NOW + timedelta(days=7)).isoformat(),
            },
            NOW,
        )


def monitor(now=NOW):
    return {"at": now.isoformat(), "status": "complete", "coverage_gaps": 0}


def test_stage_preserves_consumption_and_requires_prior_healthy_weekday(db):
    installed(db)
    with db.begin() as s:
        advance(s, ACCOUNT, 15, CUTOVER, now=NOW, monitoring=monitor(), verified_available=3)
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 15
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat(), prospective=True) == 1
        assert ledger.control(s, ACCOUNT).data["prospective_policy"]["legacy_external_unknown"]
    with pytest.raises(CommunicationError, match="healthy_preceding"), db.begin() as s:
        advance(s, ACCOUNT, 20, CUTOVER, now=NOW, monitoring=monitor(), verified_available=3)
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=c.epoch, approval_hash=CUTOVER, now=NOW)
        assert record_health(s, ACCOUNT, monitor(), 3, now=NOW)["healthy"]
        ledger.set_stop(s, ACCOUNT, True, now=NOW)
    tomorrow = NOW + timedelta(days=1)
    with db.begin() as s:
        advance(
            s,
            ACCOUNT,
            20,
            CUTOVER,
            now=tomorrow,
            monitoring=monitor(tomorrow),
            verified_available=2,
        )
        assert ledger.accounting(s, ACCOUNT, tomorrow)["limit"] == 20
    with pytest.raises(CommunicationError, match="healthy_preceding"), db.begin() as s:
        advance(
            s,
            ACCOUNT,
            30,
            CUTOVER,
            now=tomorrow,
            monitoring=monitor(tomorrow),
            verified_available=2,
        )


@pytest.mark.parametrize(
    "change",
    [
        {"verified_available": 0},
        {"provider_warning": True},
        {"monitoring": {"status": "partial", "coverage_gaps": 1, "at": NOW.isoformat()}},
    ],
)
def test_unhealthy_or_no_fresh_demand_holds_stage(db, change):
    installed(db)
    with pytest.raises(CommunicationError), db.begin() as s:
        advance(
            s,
            ACCOUNT,
            15,
            CUTOVER,
            **{"now": NOW, "monitoring": monitor(), "verified_available": 2, **change},
        )
    with db() as s:
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 10


def test_expired_stage_cannot_renew_authorization(db):
    installed(db)
    later = NOW + timedelta(days=8)
    with pytest.raises(CommunicationError, match="expired"), db.begin() as s:
        advance(s, ACCOUNT, 15, CUTOVER, now=later, monitoring=monitor(later), verified_available=2)


def operator_approval(s):
    from app.applications.domain import digest

    policy = ledger.control(s, ACCOUNT).data["prospective_policy"]
    return {
        "approved": True,
        "actor": "user",
        "action": "set_outreach_weekday_ceiling",
        "limit": 20,
        "account_sha256": ledger.account_key(ACCOUNT),
        "previous_policy_sha256": digest(policy),
        "expires_at": policy["expires_at"],
        "approval_sha256": CUTOVER,
    }


def test_explicit_ceiling_preserves_bounce_usage_expiry_and_blocks_further_escalation(db):
    from app.outreach.execution_models import Operation

    installed(db)
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        before = dict(c.data)
        r = s.get(Operation, "healthy-initial")
        r.data = {**r.data, "delivery": "bounced", "monitoring": {"followup_stop": True}}
        original = dict(r.data)
        approval = operator_approval(s)
        receipt = set_operator_ceiling(s, ACCOUNT, 20, approval, monitoring=monitor(), now=NOW)
        assert not receipt["automatic_stage_health_cleared"]
        assert c.stopped
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 20
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat(), prospective=True) == 1
        assert r.data == original
        assert c.data["baseline"] == before["baseline"]
        assert c.data["optouts"] == before["optouts"]
        assert c.data["prospective_policy"]["expires_at"] == approval["expires_at"]
        assert set_operator_ceiling(s, ACCOUNT, 20, approval, monitoring=monitor(), now=NOW)[
            "replayed"
        ]
        assert len(c.data["stage_history"]) == 1
    with pytest.raises(CommunicationError, match="operator_ceiling"), db.begin() as s:
        advance(s, ACCOUNT, 30, CUTOVER, now=NOW, monitoring=monitor(), verified_available=3)


@pytest.mark.parametrize(
    "change",
    [
        {"approved": False},
        {"limit": 30},
        {"previous_policy_sha256": "0" * 64},
        {"expires_at": (NOW + timedelta(days=8)).isoformat()},
    ],
)
def test_explicit_ceiling_requires_exact_current_approval(db, change):
    installed(db)
    with pytest.raises(CommunicationError), db.begin() as s:
        set_operator_ceiling(
            s, ACCOUNT, 20, {**operator_approval(s), **change}, monitoring=monitor(), now=NOW
        )
    with db() as s:
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 10


@pytest.mark.parametrize(
    "status,delivery,held",
    [
        ("uncertain", "unknown", False),
        ("reserved", "unknown", False),
        ("dispatching", "unknown", False),
        ("accepted", "delayed", True),
        ("accepted", "bounced", False),
    ],
)
def test_explicit_ceiling_does_not_clear_unresolved_attempts_or_unprotected_bounces(
    db, status, delivery, held
):
    from app.outreach.execution_models import Operation

    installed(db)
    with db.begin() as s:
        r = s.get(Operation, "healthy-initial")
        r.status = status
        r.data = {**r.data, "delivery": delivery, "monitoring": {"followup_stop": held}}
    with pytest.raises(CommunicationError), db.begin() as s:
        set_operator_ceiling(s, ACCOUNT, 20, operator_approval(s), monitoring=monitor(), now=NOW)
    with db() as s:
        assert ledger.accounting(s, ACCOUNT, NOW)["limit"] == 10


def test_operator_ceiling_still_requires_stop_current_monitor_and_live_expiry(db):
    installed(db)
    with pytest.raises(CommunicationError, match="current_monitoring"), db.begin() as s:
        set_operator_ceiling(
            s,
            ACCOUNT,
            20,
            operator_approval(s),
            monitoring=monitor(NOW - timedelta(hours=1)),
            now=NOW,
        )
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=c.epoch, approval_hash=CUTOVER, now=NOW)
    with pytest.raises(CommunicationError, match="stop_required"), db.begin() as s:
        set_operator_ceiling(s, ACCOUNT, 20, operator_approval(s), monitoring=monitor(), now=NOW)
    with db.begin() as s:
        ledger.set_stop(s, ACCOUNT, True, now=NOW)
    with pytest.raises(CommunicationError, match="expired"), db.begin() as s:
        set_operator_ceiling(
            s, ACCOUNT, 20, operator_approval(s), monitoring=monitor(), now=NOW + timedelta(days=8)
        )
