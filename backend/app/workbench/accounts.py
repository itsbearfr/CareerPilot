"""Closed by default. The host supplies a verified session resolver and memberships."""

from copy import deepcopy
from dataclasses import dataclass
from threading import RLock
from typing import Literal

from app.workbench.planner import fingerprint

KINDS = {
    "search",
    "documents",
    "oauth_ref",
    "tasks",
    "events",
    "profile",
    "chat",
    "cache",
    "recommendations",
    "applications",
    "contacts",
}


@dataclass(frozen=True)
class Principal:
    account: str
    workspace: str
    role: Literal["member", "operator"] = "member"


class Accounts:
    def __init__(self, resolve, memberships, enabled=False):
        self.enabled = enabled
        self.resolve = resolve
        self.memberships = memberships
        self._entries = {}
        self.lock = RLock()

    def scope(self, session):
        user = self.resolve(session) if self.enabled else None
        if (
            not isinstance(user, Principal)
            or not user.workspace
            or not user.account
            or user not in self.memberships
            or user.workspace == "operator"
            or user.account == "operator"
            or user.role != "member"
        ):
            raise PermissionError("unavailable")
        return fingerprint([user.account, user.workspace])

    def store(self, session, kind, key, value):
        with self.lock:
            scope = self.scope(session)
            if kind not in KINDS or not key:
                raise ValueError("record_type")
            self._entries[scope, kind, key] = deepcopy(value)

    def read(self, session, kind, key):
        with self.lock:
            return deepcopy(self._entries.get((self.scope(session), kind, key)))

    def download(self, session, key):
        record = self.read(session, "documents", key)
        if not isinstance(record, bytes):
            raise FileNotFoundError
        return record

    def stream(self, session):
        with self.lock:
            scope = self.scope(session)
            keys = [k for (owner, kind, k) in self._entries if owner == scope and kind == "events"]
        for key in keys:
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            item = self.read(session, "events", key)
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            yield item

    def run(self, session, task):
        with self.lock:
            scope = self.scope(session)
            ticket = self.read(session, "tasks", task)
            if not ticket or self.scope(session) != scope:
                raise PermissionError("unavailable")
            result = self.read(session, "search", ticket["search"])
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            return result

    def legacy(self, session, read_operator):
        user = self.resolve(session) if self.enabled else None
        if user != Principal("operator", "operator", "operator") or user not in self.memberships:
            raise PermissionError("unavailable")
        return read_operator()


class DurableAccounts(Accounts):
    """Optional storage for a separate, verified host. Never share operator row contents."""

    def __init__(self, resolve, memberships, sessions, enabled=False):
        super().__init__(resolve, memberships, enabled)
        self.sessions = sessions

    @staticmethod
    def _row(db, scope, write=False):
        from sqlalchemy import text

        from app.repositories.planning import PlanningState

        row_id = "acct-" + scope[:25]
        if write:
            db.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": int(scope[:15], 16)}
            )
        row = db.get(PlanningState, row_id)
        if row is not None and row.data.get("owner") != scope:
            raise PermissionError("unavailable")
        if write and row is None:
            row = PlanningState(id=row_id, version=0, data={"owner": scope, "records": {}})
            db.add(row)
        return row

    def store(self, session, kind, key, value):
        import base64
        import json

        scope = self.scope(session)
        if kind not in KINDS or not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise ValueError("record_type")
        if kind == "documents":
            if not isinstance(value, bytes) or len(value) > 5_000_000:
                raise ValueError("document")
            value = base64.b64encode(value).decode("ascii")
        elif len(json.dumps(value, allow_nan=False)) > 100000:
            raise ValueError("size")
        with self.sessions.begin() as db:
            row = self._row(db, scope, True)
            data = deepcopy(row.data)
            records = data["records"].setdefault(kind, {})
            if key not in records and len(records) >= 100:
                raise ValueError("record_limit")
            records[key] = value
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            row.data = data
            row.version += 1

    def read(self, session, kind, key):
        import base64

        scope = self.scope(session)
        with self.sessions() as db:
            row = self._row(db, scope)
            if row is None:
                return None
            value = row.data["records"].get(kind, {}).get(key)
        if self.scope(session) != scope:
            raise PermissionError("session_changed")
        if kind == "documents" and value is not None:
            return base64.b64decode(value, validate=True)
        return value

    def stream(self, session):
        scope = self.scope(session)
        with self.sessions() as db:
            row = self._row(db, scope)
            keys = list(row.data["records"].get("events", {})) if row else []
        for key in keys:
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            item = self.read(session, "events", key)
            if self.scope(session) != scope:
                raise PermissionError("session_changed")
            yield item

    def run(self, session, task):
        scope = self.scope(session)
        ticket = self.read(session, "tasks", task)
        if not ticket or self.scope(session) != scope:
            raise PermissionError("unavailable")
        result = self.read(session, "search", ticket["search"])
        if self.scope(session) != scope:
            raise PermissionError("session_changed")
        return result
