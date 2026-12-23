"""Revocable durable references. Transport carries only scope, key, lane and revision."""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.orm import Session, sessionmaker

from app.dashboard import ownership, student
from app.workbench import job_queue, worker
from app.workbench.common import clock
from app.workbench.planner import fingerprint


def enabled():
    return student.enabled() and os.getenv("CAREERPILOT_LOCAL_JOBS") == "process"


def bind(task, key):
    grant = ownership._current.get()
    student.require(type(grant) is ownership.Grant and type(grant.accounts) is student.Directory)
    who = grant.accounts.get(grant.session)
    student.require(who.role == "owner" and task["queue"] in worker.QUEUES[:3])
    scope = grant.verify()
    student.require(scope == who.space and task["scope"] == "host:" + scope)
    task["authority"] = dict(
        actor=who.actor,
        generation=who.generation,
        scope=scope,
        operation=task["queue"],
        revision=task["revision"],
        job=key,
        expires=(clock() + timedelta(minutes=10)).isoformat(),
        checksum=task["checksum"],
    )


def accepts(task, key):
    cap = ownership._current.get()
    if "authority" not in task:
        return not isinstance(cap, JobGrant)
    return (
        enabled()
        and isinstance(cap, JobGrant)
        and cap.binding == task["authority"]
        and cap.key == key
    )


@dataclass(frozen=True)
class JobGrant:
    engine: object
    user: object
    key: str
    binding: dict
    session = None

    @property
    def accounts(self):
        return self

    def check(self, s, lock=False):
        ref = self.binding
        owner = ownership.namespace(self.user)
        student.require(enabled() and ref["scope"] == owner and ref["job"] == self.key)
        role = student.check_actor(s, self.user, ref["actor"], ref["generation"], lock=lock)
        student.require(role == "owner" and clock() < datetime.fromisoformat(ref["expires"]))
        return owner

    def verify(self):
        with Session(self.engine) as s:
            return self.check(s)

    def fence(self, s, _, user):
        student.require(self.engine is s.get_bind() and self.user == user)
        self.check(s, True)


def resolve(engine, user, envelope):
    owner = ownership.namespace(user)
    student.require(enabled() and set(envelope) == {"scope", "id", "revision", "queue"})
    key = envelope["id"]
    rev = envelope["revision"]
    lane = envelope["queue"]
    student.require(
        envelope["scope"] == owner
        and isinstance(key, str)
        and re.fullmatch("[0-9a-f]{64}", key)
        and type(rev) is int
        and rev > 0
        and lane in worker.QUEUES[:3]
    )
    with Session(engine) as s:
        ownership.verify_database(s, owner)
        scope = "host:" + owner
        task = job_queue.get(job_queue.read(s, scope), key)
        ref = task.get("authority")
        student.require(
            ref
            and task["revision"] == rev == ref["revision"]
            and task["queue"] == lane == ref["operation"]
            and ref["checksum"] == task["checksum"]
            and key == fingerprint([scope, lane, task["resource"], rev])
        )
        grant = JobGrant(engine, user, key, ref)
        grant.check(s)
        return grant


def product(engine, user, folder, rows, now):
    from app.assistant.service import Workspace
    from app.profiles.store import Profiles
    from app.workbench.simulation import Recording, Rehearsal

    student.require(
        enabled()
        and user != ownership.OPERATOR
        and folder.resolve() == folder
        and folder.name.startswith("ingestion-")
        and folder.parent == Path(__file__).resolve().parents[3] / "private"
    )
    student.target(engine, folder)
    with Session(engine) as s:
        tag = student.directory(s, user).data["ticket"]
        proof = folder / "documents" / ".student"
        student.require(proof.resolve() == proof and proof.read_text("ascii") == tag)
    sessions = sessionmaker(engine)
    owner = ownership.namespace(user)
    ownership.protect_transactions(sessions, owner)
    lab = Rehearsal(engine, owner, folder, now, Recording(engine))
    root = ownership.storage(folder / "documents", user)
    return SimpleNamespace(
        state=SimpleNamespace(
            principal=user,
            sessions=sessions,
            profiles=Profiles(sessions),
            assistant=Workspace(sessions, root, catalog=rows),
            catalog=rows,
            boards=None,
            automation_lab=lab,
            automation_clock=lambda: lab.now,
            report_lab=lab,
            agenda_clock=lambda: lab.now,
        )
    )


def deliver(app, envelope):
    from app.workbench import diagnostics, jobs

    try:
        grant = resolve(app.state.sessions.kw["bind"], app.state.principal, envelope)
        token = ownership._current.set(grant)
        try:
            state = jobs.consume(app, grant.key, envelope["revision"], standalone=True)
            diagnostics.event("consumer", grant.key, state)
            return state
        finally:
            ownership._current.reset(token)
    except Exception:
        diagnostics.event("consumer", None, "denied")
        return "denied"
