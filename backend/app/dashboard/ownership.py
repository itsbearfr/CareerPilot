"""Verified session bindings for the local product. No credential issuer or selector login."""

from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import event, text
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.repositories.planning import PlanningState, ProductBase
from app.workbench.accounts import Accounts, Principal
from app.workbench.planner import fingerprint

OPERATOR = Principal("operator", "operator", "operator")
MARKER = "workspace-authority"


def namespace(user):
    if user == OPERATOR:
        return "operator"
    if (
        not isinstance(user, Principal)
        or user.role != "member"
        or not all(
            isinstance(v, str) and v.strip() and v != "operator"
            for v in (user.account, user.workspace)
        )
    ):
        raise PermissionError("unavailable")
    return fingerprint([user.account, user.workspace])


def provision_empty(engine, user, *, bootstrap=None):
    """Explicit host setup before migrations. Never adopt a pre-existing database on login."""
    owner = namespace(user)
    url = engine.url
    if (
        owner == "operator"
        or url.host not in ("127.0.0.1", "localhost")
        or url.database != "careerpilot_test"
        or url.query
        or url.drivername != "postgresql+psycopg"
    ):
        raise ValueError("empty_disposable_database_required")
    with engine.begin() as c:
        if not c.scalar(
            text(
                "SELECT current_database()='careerpilot_test' AND "
                "current_user=pg_get_userbyid(datdba) "
                "AND shobj_description(oid,'pg_database')='careerpilot-phase0-disposable' "
                "AND inet_server_addr() IN ('127.0.0.1','::1') FROM pg_database "
                "WHERE datname=current_database()"
            )
        ):
            raise ValueError("empty_disposable_database_required")
        c.execute(text("SELECT pg_advisory_xact_lock(710051229)"))
        if c.scalar(
            text(
                "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname NOT LIKE 'pg_%' "
                "AND schemaname <> 'information_schema')"
            )
        ):
            raise ValueError("existing_data_requires_review")
        c.execute(text("CREATE SCHEMA dashboard_local"))
        ProductBase.metadata.create_all(c)
        c.execute(
            PlanningState.__table__.insert().values(id=MARKER, version=1, data={"owner": owner})
        )
        if bootstrap is not None:
            c.execute(
                PlanningState.__table__.insert().values(
                    id="student-members-v1", version=1, data=bootstrap
                )
            )


def verify_database(s, expected):
    if not s.scalar(text("SELECT to_regclass('dashboard_local.planning_state')")):
        if expected != "operator":
            raise ValueError("workspace_binding_required")
        return
    marker = s.get(PlanningState, MARKER)
    if marker is None and expected == "operator":
        return
    if marker is None or expected == "operator" or marker.data != {"owner": expected}:
        raise ValueError("workspace_binding_required")


@dataclass(frozen=True)
class Grant:
    accounts: Accounts
    session: str
    user: Principal

    def verify(self):
        accounts = self.accounts
        if (
            not self.session
            or not accounts.enabled
            or accounts.resolve(self.session) != self.user
            or self.user not in accounts.memberships
        ):
            raise PermissionError("unavailable")
        return namespace(self.user)

    @property
    def stamp(self):
        return fingerprint([self.session, namespace(self.user)])


_current = ContextVar("workspace_access", default=None)


def task_scope():
    # Old operator tasks remain local. A task queued using a verified grant
    # must never be adopted by a disconnected operator-only consumer.
    grant = _current.get()
    return "host:" + grant.verify() if grant else "operator"


def revalidate(expected=None):
    grant = _current.get()
    owner = grant.verify() if grant else "operator"
    if expected is not None and owner != expected:
        raise PermissionError("unavailable")
    return owner


def protect_transactions(sessions, owner):
    @event.listens_for(sessions, "before_commit")
    def check(session):
        if _current.get() or owner != "operator":
            revalidate(owner)
            grant = _current.get()
            if grant and hasattr(grant.accounts, "fence"):
                grant.accounts.fence(session, grant.session, grant.user)


def authorize(request, accounts, user):
    # A selector can narrow an authenticated choice, never select an identity.
    for selectors in (
        request.headers.getlist("x-workspace"),
        request.query_params.getlist("workspace"),
        request.query_params.getlist("workspace_id"),
        request.headers.getlist("x-workspace-id"),
    ):
        if selectors and selectors != [user.workspace]:
            raise HTTPException(403, "workspace_unavailable")
    if accounts is None:
        if user != OPERATOR:
            raise HTTPException(401, "local_login_required")
        return None
    cookies = [pair.strip() for h in request.headers.getlist("cookie") for pair in h.split(";")]
    if sum(pair.partition("=")[0].strip() == "cp_local" for pair in cookies) != 1:
        raise HTTPException(401, "local_login_required")
    session = request.cookies.get("cp_local", "")
    grant = Grant(accounts, session, user)
    try:
        grant.verify()
    except PermissionError:
        raise HTTPException(401, "local_login_required") from None
    if hasattr(accounts, "permits") and not accounts.permits(
        session, request.url.path, request.method
    ):
        raise HTTPException(403, "workspace_unavailable")
    stamps = request.headers.getlist("x-workspace-scope")
    if stamps and stamps != [grant.stamp]:
        raise HTTPException(401, "local_login_required")
    return grant


def permitted(path, method):
    # Local member capabilities only. No operator bootstrap, migration, legacy
    # execution routers, provider adapters, workflow triggers or system controls.
    if path in ("/v2", "/v2/") or path.startswith("/v2/assets/"):
        return method == "GET"
    if path.startswith("/api/v2/"):
        return path.rstrip("/") not in {"/api/v2/legacy", "/api/v2/migration"}
    if path.startswith("/api/product/assistant/") and method == "GET":
        return path.startswith(
            ("/api/product/assistant/download/", "/api/product/assistant/documents/")
        )
    return False


async def guarded(request, call_next, accounts, user):
    try:
        grant = authorize(request, accounts, user)
        if user != OPERATOR and not permitted(request.url.path, request.method):
            raise HTTPException(403, "workspace_unavailable")
        token = _current.set(grant)
        try:
            request.state.workspace_stamp = grant.stamp if grant else None
            response = await call_next(request)
            if grant:
                grant.verify()
                response.headers["X-Workspace-Scope"] = grant.stamp
                chunks = response.body_iterator

                async def protected_body():
                    async for chunk in chunks:
                        try:
                            grant.verify()
                        except PermissionError:
                            return
                        yield chunk

                response.body_iterator = protected_body()
            return response
        finally:
            _current.reset(token)
    except (HTTPException, PermissionError) as error:
        status = error.status_code if isinstance(error, HTTPException) else 401
        return JSONResponse(
            {"detail": "workspace_unavailable"},
            status_code=status,
            headers={"Cache-Control": "no-store"},
        )


class WorkspaceHost:
    """A trusted resolver selects an explicitly provisioned product, never a client path."""

    def __init__(self, accounts, products):
        self.accounts = accounts
        self.products = {}
        roots = set()
        for app in products:
            user = app.state.principal
            key = namespace(user)
            if app.state.accounts is not accounts or key in self.products:
                raise ValueError("ambiguous_workspace")
            root = app.state.assistant.root
            if any(root.is_relative_to(p) or p.is_relative_to(root) for p in roots):
                raise ValueError("ambiguous_workspace_storage")
            roots.add(root)
            self.products[key] = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                await send({"type": message["type"] + ".complete"})
                if message["type"] == "lifespan.shutdown":
                    return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope)
        session = request.cookies.get("cp_local")
        try:
            if not session or not self.accounts.enabled:
                raise PermissionError
            user = self.accounts.resolve(session)
            app = self.products.get(namespace(user))
            if not app or user not in self.accounts.memberships:
                raise PermissionError
        except PermissionError:
            response = JSONResponse(
                {"detail": "local_login_required"},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
            return await response(scope, receive, send)
        await app(scope, receive, send)


def storage(root, user):
    base = Path(root).resolve()
    target = base / namespace(user)
    if target.resolve() != target:
        raise ValueError("workspace_storage_required")
    return target
