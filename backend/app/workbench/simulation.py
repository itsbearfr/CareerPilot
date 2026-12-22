"""Explicit in-process capability for the disposable student rehearsal only."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.applications.domain import digest
from app.integrations.gmail_controlled_send import verify_sent
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_domain import IST, require, sha
from app.repositories.planning import PlanningState


class Recording:
    """One disposable engine only. Observations commit independently of the executor."""

    def __init__(self, engine):
        self.engine = engine
        self.before = None
        self.after = None
        self.lose_ack = False
        self.calls = []

    def prepare(self, approval, package, raw):
        require(
            package.account.endswith(".invalid")
            and package.recipient.endswith(".invalid")
            and sha(raw) == approval.raw_sha256
            and package.fingerprint() == approval.package_sha256,
            "recording_boundary",
        )
        if self.before:
            self.before()

    def send(self, approval, package, raw):
        op = approval.operation_id
        self.calls.append(op)
        identity = dict(
            id="mail-" + digest(op)[:32],
            threadId=(package.reply or {}).get("thread_id", "thread-" + digest(op)[:32]),
        )
        resource = dict(**identity, labelIds=["SENT"], raw=urlsafe_b64encode(raw).decode())
        with Session(self.engine) as s, s.begin():
            s.add(
                PlanningState(
                    id="fake-" + uuid4().hex[:24],
                    version=1,
                    data=dict(operation=op, account=package.account, resource=resource),
                )
            )
        if self.after:
            self.after()
        if self.lose_ack:
            raise TimeoutError("simulated_ack_loss")
        return identity

    def observed(self, op):
        with Session(self.engine) as s:
            rows = [
                r.data
                for r in s.scalars(select(PlanningState).where(PlanningState.id.like("fake-%")))
                if r.data["operation"] == op
            ]
        require(len(rows) == 1, "ambiguous_or_absent_recording")
        return rows[0]

    def verify(self, approval, package, receipt):
        item = self.observed(approval.operation_id)
        require(item["account"] == package.account, "wrong_recording")
        return verify_sent(
            item["resource"], package, approval.operation_id, receipt["id"], receipt.get("threadId")
        )

    def reconcile(self, approval, package):
        require(
            approval.account == package.account
            and approval.package_sha256 == package.fingerprint(),
            "wrong_reconciliation",
        )
        return self.verify(approval, package, {"id": approval.message_id})


@dataclass
class Rehearsal:
    engine: object
    owner: str
    folder: Path
    now: datetime
    transport: Recording
    history: object = None
    followup_policy: dict | None = None
    weekdays: bool = True
    sender: str = "student@study.invalid"
    limit: int = 10

    def verify(self, session, owner):
        from app.dashboard.ownership import verify_database

        url = self.engine.url
        if (
            type(self.transport) is not Recording
            or self.transport.engine is not self.engine
            or self.engine is not session.get_bind()
            or url.host != "127.0.0.1"
            or url.database != "careerpilot_test"
            or url.query
            or self.owner != owner
            or owner == "operator"
            or not self.sender.endswith(".invalid")
            or not self.folder.name.startswith("ingestion-")
            or self.folder.parent.name != "private"
            or self.folder.resolve() != self.folder
            or Path(session.scalar(text("show data_directory"))).resolve() != self.folder / "data"
            or not session.scalar(
                text(
                    "SELECT current_database()='careerpilot_test' AND current_user='phase0_test' "
                    "AND pg_get_userbyid(datdba)=current_user AND "
                    "shobj_description(oid,'pg_database')='careerpilot-phase0-disposable' "
                    "AND inet_server_addr()='127.0.0.1' FROM pg_database "
                    "WHERE datname=current_database()"
                )
            )
        ):
            raise HTTPException(409, "simulation_unavailable")
        verify_database(session, owner)


def runtime(app, s):
    from app.dashboard.ownership import revalidate

    demo = getattr(app.state, "outreach_rehearsal", None)
    if demo is not None:
        if type(demo) is not Rehearsal:
            raise HTTPException(409, "simulation_unavailable")
        demo.verify(s, revalidate())
    return demo


def prepare_fixture(demo):
    """Bootstrap an empty disposable control. Never re-arm an existing STOP."""
    from app.outreach.execution_domain import Baseline
    from app.outreach.execution_models import Control

    now = demo.now
    with Session(demo.engine) as s, s.begin():
        demo.verify(s, demo.owner)
        ledger.lock(s)
        if s.get(Control, ledger.account_key(demo.sender)):
            return
        mark = digest(["fixture", demo.owner, demo.sender])
        ledger.baseline(
            s,
            Baseline(
                account=demo.sender,
                day=now.astimezone(IST).date().isoformat(),
                unenumerated_upper_bound=0,
                exclusive_execution_verified=True,
                coverage_evidence=mark,
                containment_evidence=mark,
                captured_at=now,
                expires_at=now + timedelta(minutes=25),
            ),
            now,
        )
        s.flush()
        ledger.install_prospective_policy(
            s,
            demo.sender,
            dict(
                scope="careerpilot_prospective_only",
                actor="user",
                legacy_external_unknown=True,
                limit=10,
                approval_sha256=mark,
                starts_at=now.isoformat(),
                expires_at=(now + timedelta(days=7)).isoformat(),
                weekday_only=demo.weekdays,
            ),
            now,
        )
        ledger.set_stop(
            s,
            demo.sender,
            False,
            expected_epoch=ledger.control(s, demo.sender).epoch,
            approval_hash=mark,
            now=now,
        )


def remaining(demo, s):
    if not demo:
        return 0
    try:
        b = ledger.accounting(s, demo.sender, demo.now)
        if ledger.control(s, demo.sender).stopped:
            return 0
        return max(
            0,
            min(b["limit"], demo.limit) - ledger.usage(s, demo.sender, b["day"], prospective=True),
        )
    except CommunicationError:
        return 0
