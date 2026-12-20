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
            yield self.read(session, "events", key)

    def run(self, session, task):
        with self.lock:
            ticket = self.read(session, "tasks", task)
            if not ticket:
                raise PermissionError("unavailable")
            return self.read(session, "search", ticket["search"])

    def legacy(self, session, read_operator):
        user = self.resolve(session) if self.enabled else None
        if user != Principal("operator", "operator", "operator") or user not in self.memberships:
            raise PermissionError("unavailable")
        return read_operator()
