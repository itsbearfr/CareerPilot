# ruff: noqa: F401, F811
from datetime import timedelta

import pytest
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_models import Operation
from sqlalchemy import select
from test_controlled_outreach_executor import ACCOUNT, NOW, db
from test_outreach_stages import installed


def extend(s, **changes):
    args = dict(
        expected_expiry=NOW + timedelta(days=7),
        expires_at=NOW + timedelta(days=21),
        approval_sha256="a" * 64,
        now=NOW,
    )
    ledger.extend_prospective_policy(s, ACCOUNT, **{**args, **changes})


def test_renewal_preserves_accounting_start_and_replay(db):
    installed(db)
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        before = dict(c.data)
        operation = s.get(Operation, "healthy-initial")
        opdata = dict(operation.data)
        extend(s)
        epoch = c.epoch
        extend(s)
        assert c.epoch == epoch and len(c.data["renewal_history"]) == 1
        assert (
            c.data["prospective_policy"]["starts_at"] == before["prospective_policy"]["starts_at"]
        )
        assert c.data["prospective_policy"]["limit"] == 10
        assert c.stopped and operation.data == opdata
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat(), prospective=True) == 1
        assert len(list(s.scalars(select(Operation)))) == 1
        assert ledger.accounting(s, ACCOUNT, NOW + timedelta(days=8))["limit"] == 10


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"expires_at": NOW + timedelta(days=22)}, "renewal_window_invalid"),
        ({"expected_expiry": NOW + timedelta(days=8)}, "renewal_expected_expiry_changed"),
        ({"approval_sha256": "invalid"}, "explicit_renewal_approval_required"),
        ({"now": NOW + timedelta(days=7)}, "renewal_window_invalid"),
    ],
)
def test_invalid_renewal_never_changes_policy(db, changes, reason):
    installed(db)
    with pytest.raises(CommunicationError, match=reason), db.begin() as s:
        extend(s, **changes)
    with db() as s:
        assert not ledger.control(s, ACCOUNT).data.get("renewal_history")


def test_renewal_requires_stop_and_forbids_approval_reuse(db):
    installed(db)
    with db.begin() as s:
        extend(s)
    with pytest.raises(CommunicationError, match="renewal_replay_conflict"), db.begin() as s:
        extend(s, expected_expiry=NOW + timedelta(days=21), expires_at=NOW + timedelta(days=35))
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=c.epoch, approval_hash="b" * 64, now=NOW)
    with pytest.raises(CommunicationError, match="stop_required"), db.begin() as s:
        extend(s)
