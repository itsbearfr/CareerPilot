"""Loopback-only synthetic identity fixture. No password login or provider transport."""

import os
import secrets
import time
from copy import deepcopy
from dataclasses import dataclass
from html import escape
from threading import RLock

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.dashboard import ownership
from app.repositories.planning import PlanningState
from app.workbench.accounts import Accounts
from app.workbench.planner import fingerprint

DIRECTORY = "student-members-v1"
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
}


def require(value):
    if not value:
        raise PermissionError("student_access_unavailable")


def enabled():
    return os.getenv("CAREERPILOT_STUDENT_LAB") == "1"


def target(engine, folder):
    url = engine.url
    require(
        url.host == "127.0.0.1"
        and url.database == "careerpilot_test"
        and url.username == "phase0_test"
        and url.drivername == "postgresql+psycopg"
        and not url.query
    )
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT current_database(),current_user,pg_get_userbyid(datdba),"
                "shobj_description(oid,'pg_database'),inet_server_addr()::text,inet_server_port(),"
                "current_setting('data_directory') FROM pg_database "
                "WHERE datname=current_database()"
            )
        ).one()
        require(
            row[:4]
            == ("careerpilot_test", "phase0_test", "phase0_test", "careerpilot-phase0-disposable")
        )
        require(
            row[4].split("/")[0] == "127.0.0.1"
            and row[5] == url.port
            and type(folder)(row[6]).resolve() == folder / "data"
        )


def directory(s, principal, lock=False):
    ownership.verify_database(s, ownership.namespace(principal))
    stmt = (
        select(PlanningState)
        .where(PlanningState.id == DIRECTORY)
        .execution_options(populate_existing=True)
    )
    row = s.scalar(stmt.with_for_update() if lock else stmt)
    require(row and row.data["space"] == ownership.namespace(principal) and row.data["ready"])
    return row


def provision(engine, folder, principal, receipt, upgrade):
    """Reserve a new DB and root together. Only the original receipt permits repair."""
    require(enabled() and principal != ownership.OPERATOR and len(receipt) >= 32)
    folder = folder.resolve()
    target(engine, folder)
    expected = ownership.namespace(principal)
    ticket = fingerprint([receipt, expected])
    root = folder / "documents"
    proof = root / ".student"
    with engine.connect() as gate:
        gate.execute(text("SELECT pg_advisory_lock(710051251)"))
        try:
            existing = gate.scalar(text("SELECT to_regclass('dashboard_local.planning_state')"))
            if not existing:
                require(not root.exists() and not root.is_symlink())
                ownership.provision_empty(
                    engine,
                    principal,
                    bootstrap=dict(space=expected, ticket=ticket, ready=False, people={}),
                )
            with Session(engine) as s:
                ownership.verify_database(s, expected)
                row = s.get(PlanningState, DIRECTORY)
                require(row and row.data["ticket"] == ticket)
                ready = row.data["ready"]
            require(root.resolve() == root and proof.resolve() == proof)
            if not root.exists():
                require(not ready)
                root.mkdir()
                with proof.open("x", encoding="ascii") as stream:
                    stream.write(ticket)
            require(proof.is_file() and proof.read_text("ascii") == ticket)
            if ready:
                return
            upgrade()
            target(engine, folder)
            with Session(engine) as s, s.begin():
                ownership.verify_database(s, expected)
                row = s.get(PlanningState, DIRECTORY, with_for_update=True)
                require(row.data["ticket"] == ticket)
                row.data = {**row.data, "ready": True}
                row.version += 1
        finally:
            gate.execute(text("SELECT pg_advisory_unlock(710051251)"))


def subject(name):
    return fingerprint(["disposable-issuer-v1", name])


def change_access(engine, principal, actor, role):
    """Trusted fixture setup only. No HTTP membership administration."""
    require(enabled() and role in ("owner", "member", "removed"))
    with Session(engine) as s, s.begin():
        row = directory(s, principal, True)
        data = deepcopy(row.data)
        people = data["people"]
        require(actor in people or len(people) < 64)
        prev = people.get(actor, {})
        if prev.get("role") != role:
            people[actor] = dict(role=role, generation=prev.get("generation", 0) + 1)
            row.data = data
            row.version += 1


class FixtureIssuer:
    """Only the isolated launcher injects an expiring one-use assertion."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.proofs = {}
        self.lock = RLock()

    def issue(self, name):
        require(enabled())
        with self.lock:
            self.proofs = {k: v for k, v in self.proofs.items() if v[1] > self.clock()}
            require(len(self.proofs) < 64)
            key = secrets.token_urlsafe(32)
            self.proofs[key] = (subject(name), self.clock() + 120)
            return key

    def consume(self, key):
        with self.lock:
            item = self.proofs.pop(key, None)
            return item[0] if item and item[1] > self.clock() else None


@dataclass(frozen=True)
class Login:
    actor: str
    until: float
    space: str = ""
    generation: int = 0
    role: str = ""


def check_actor(s, principal, actor, generation, *, lock=False):
    info = directory(s, principal, lock).data["people"].get(actor, {})
    require(info.get("generation") == generation and info.get("role") in {"owner", "member"})
    return info["role"]


class Directory(Accounts):
    def __init__(self, targets, issuer):
        require(enabled() and len(targets) <= 12)
        self.targets = targets
        self.issuer = issuer
        self.clock = issuer.clock
        self.logins = {}
        super().__init__(self.lookup, {t[1] for t in targets.values()}, enabled=True)
        for key, (engine, principal, folder) in targets.items():
            require(key == ownership.namespace(principal) and principal != ownership.OPERATOR)
            target(engine, folder)
            with Session(engine) as s:
                row = directory(s, principal)
                proof = folder / "documents" / ".student"
                require(proof.resolve() == proof and proof.read_text("ascii") == row.data["ticket"])

    def get(self, key):
        with self.lock:
            record = self.logins.get(key)
            require(enabled() and record and self.clock() < record.until)
            return record

    def rotate(self, old, record):
        with self.lock:
            self.logins.pop(old, None)
            self.logins = {k: v for k, v in self.logins.items() if self.clock() < v.until}
            require(len(self.logins) < 128)
            token = secrets.token_urlsafe(32)
            self.logins[token] = record
            return token

    def choices(self, login):
        found = {}
        for key, (engine, principal, _) in self.targets.items():
            with Session(engine) as s:
                info = directory(s, principal).data["people"].get(login.actor, {})
                if info.get("role") in {"member", "owner"}:
                    found[key] = info
        return found

    def lookup(self, key):
        record = self.get(key)
        require(record.space in self.targets)
        engine, user, _ = self.targets[record.space]
        with Session(engine) as s:
            check_actor(s, user, record.actor, record.generation)
        return user

    def fence(self, s, key, user):
        record = self.get(key)
        require(record.space == ownership.namespace(user))
        check_actor(s, user, record.actor, record.generation, lock=True)
        require(self.get(key) == record)

    def permits(self, key, path, method):
        if self.get(key).role == "owner":
            return True
        privileged = (
            "/automations",
            "/jobs",
            "/tasks",
            "/outreach",
            "/rules",
            "/approvals",
            "/policy",
        )
        return method == "GET" or not any(v in path for v in privileged)


CSS = """body{margin:0;background:#0c1323;color:#f4f7ff;font:17px/1.5 system-ui}
main{max-width:30rem;margin:10vh auto;padding:2rem;background:#162138;border-radius:1.4rem}
small,a{color:#90e8dc}button{width:100%;text-align:left;border:0;border-radius:.8rem;
font:inherit;font-weight:600;padding:.9rem 1rem;margin:.4rem 0;background:#90e8dc;color:#122034}
:focus-visible{outline:3px solid #ffe29d;outline-offset:4px}"""


def page(title, content, status=200):
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<link rel="stylesheet" href="/student/style"><title>CareerPilot · Sign in</title>'
        "<main><small>CAREERPILOT · LOCAL REHEARSAL</small><h1>"
        + title
        + "</h1>"
        + content
        + "</main></html>",
        status_code=status,
        headers=HEADERS,
    )


def button(action, label):
    return (
        '<form method="post" action="/student/'
        + action
        + '"><button>'
        + escape(label)
        + "</button></form>"
    )


class StudentHost(ownership.WorkspaceHost):
    def __init__(self, accounts, products, port):
        require(enabled() and type(accounts) is Directory)
        super().__init__(accounts, products)
        self.host = f"127.0.0.1:{port}"

    def landing(self, request):
        path = request.url.path
        accounts = self.accounts
        key = request.cookies.get("cp_local", "")
        if request.method == "GET":
            if path == "/student/live":
                return JSONResponse({"live": True}, headers=HEADERS)
            if path == "/student/style":
                return Response(CSS, media_type="text/css", headers=HEADERS)
            if path != "/student":
                return Response(status_code=404, headers=HEADERS)
            try:
                record = accounts.get(key)
            except PermissionError:
                return page(
                    "Session expired" if key else "Sign in",
                    "<p>Use the test identity provided by the private launcher.</p>"
                    + button("signin", "Sign in to the local demo"),
                )
            choices = accounts.choices(record)
            action = button("logout", "Sign out")
            if (
                record.space
                and choices.get(record.space, {}).get("generation") != record.generation
            ):
                return page(
                    "Access removed",
                    "<p>Ask the workspace owner to review membership.</p>" + action,
                )
            if not choices:
                return page("No workspace", "<p>Ask the owner for access.</p>" + action)
            options = "".join(
                button("open/" + k, accounts.targets[k][1].workspace + " · " + v["role"])
                for k, v in choices.items()
            )
            return page("Choose a workspace", options + action)
        require(
            request.method == "POST"
            and request.headers.getlist("origin") == ["http://" + self.host]
        )
        require(
            request.headers.get("content-length", "0") == "0"
            and "transfer-encoding" not in request.headers
        )
        response = RedirectResponse("/student", 303, headers=HEADERS)
        if path == "/student/logout":
            with accounts.lock:
                accounts.logins.pop(key, None)
            response.delete_cookie("cp_local", httponly=True, samesite="strict")
            response.delete_cookie("cp_fixture", httponly=True, samesite="strict")
            return response
        if path == "/student/signin":
            actor = accounts.issuer.consume(request.cookies.get("cp_fixture", ""))
            if not actor:
                return page(
                    "Sign-in expired",
                    "<p>Restart the private launcher for a new test identity.</p>",
                    401,
                )
            record = Login(actor, accounts.clock() + 1800)
            response.delete_cookie("cp_fixture", httponly=True, samesite="strict")
        elif path.startswith("/student/open/"):
            old = accounts.get(key)
            space = path.rsplit("/", 1)[-1]
            info = accounts.choices(old).get(space)
            require(info and space in self.products)
            record = Login(old.actor, old.until, space, info["generation"], info["role"])
            response = RedirectResponse("/v2/", 303, headers=HEADERS)
        else:
            return Response(status_code=404, headers=HEADERS)
        with accounts.lock:
            if record.space:
                require(accounts.get(key) == old)
            fresh = accounts.rotate(key, record)
        response.set_cookie(
            "cp_local",
            fresh,
            max_age=max(1, int(record.until - accounts.clock())),
            httponly=True,
            samesite="strict",
        )
        return response

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await super().__call__(scope, receive, send)
        req = Request(scope)
        try:
            require(
                enabled()
                and req.headers.getlist("host") == [self.host]
                and req.client
                and req.client.host in ("127.0.0.1", "::1", "testclient")
            )
            for name in ("cp_local", "cp_fixture"):
                require(
                    sum(
                        part.strip().partition("=")[0] == name
                        for h in req.headers.getlist("cookie")
                        for part in h.split(";")
                    )
                    <= 1
                )
            if req.url.path.startswith("/student"):
                response = self.landing(req)
            elif req.url.path in ("/v2/", "/v2") and req.method == "GET":
                try:
                    self.accounts.lookup(req.cookies.get("cp_local", ""))
                except PermissionError:
                    response = RedirectResponse("/student", 303, headers=HEADERS)
                else:
                    response = None
            else:
                response = None
        except PermissionError:
            response = JSONResponse({"detail": "workspace_unavailable"}, 403, headers=HEADERS)
        except Exception:
            response = page(
                "Setup incomplete", "<p>Restart the private launcher and retry setup.</p>", 503
            )
        if response is None:
            return await super().__call__(scope, receive, send)
        return await response(scope, receive, send)
