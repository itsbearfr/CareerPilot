"""Local operator UI over canonical PostgreSQL lifecycle services and mandatory mocks."""

import hashlib
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.applications.api import router as application_router
from app.applications.budget_api import router as budget_router
from app.applications.budgets import Limits, bind, configure
from app.applications.domain import ApplicationError, Owner
from app.applications.fixtures import scenario
from app.applications.preparation import Package
from app.applications.service import Command, create_application, execute, snapshot
from app.browser.control import control, set_stop
from app.browser.fixtures import resume_bytes
from app.browser.local import LocalBrowser, questions_for
from app.browser.submission import MockApproval, publish, reconcile
from app.browser.worker import enqueue, recover, run_once, status
from app.integrations.gmail_sandbox import GmailAdapter, MockGmailTransport
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from app.matching.schemas import StrictModel
from app.models import (
    Application,
    ApplicationHistory,
    CampaignBudget,
    CommunicationNotification,
    IncomingCommunication,
    Outreach,
    QueueOutbox,
)
from app.outreach.api import router as communication_router
from app.outreach.notifications import MockNotifications
from app.outreach.service import view

ROOT = Path(__file__).resolve().parents[4]
STATIC = Path(__file__).parent / "static"
BLOCKERS = [
    "Bear exclusive outreach containment",
    "Unknown outstanding outreach reservations",
    "Final duplicate and opt-out clearance",
    "First live outreach",
    "Real application submission verification",
    "Hybrid production cutover",
]


class Prepare(StrictModel):
    operation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    portal: Literal["greenhouse", "lever", "ashby"]
    family: Literal["ai", "sde"] = "ai"


class Approval(StrictModel):
    expected_version: int = Field(ge=1)
    package_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    preview_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    portal: Literal["greenhouse", "lever", "ashby"]
    action: Literal["preview", "local_mock_submit"] = "preview"


class Stop(StrictModel):
    stopped: bool
    expected_generation: int


class Reconciliation(StrictModel):
    expected_version: int = Field(ge=1)


def create_dashboard(
    engine,
    access_token,
    *,
    port=8011,
    catalog=None,
    reviews=None,
    profile=None,
    history=None,
    public_discovery_enabled=False,
    production_review=False,
    campaign_factory=None,
    campaign_trigger_key=None,
    assistant_config=None,
    profiles_enabled=False,
    aurora_enabled=False,
    aurora_connected=False,
    boards=None,
    accounts=None,
    principal=None,
    storage_root=None,
    connection_status=None,
):
    from app.dashboard.ownership import (
        OPERATOR,
        guarded,
        namespace,
        protect_transactions,
        storage,
        verify_database,
    )

    if accounts is not None and principal is None:
        raise ValueError("explicit_principal_required")
    principal = OPERATOR if principal is None else principal
    scope = namespace(principal)
    if accounts is not None and (production_review or campaign_factory is not None):
        raise ValueError("disposable_workspace_required")
    if principal != OPERATOR:
        if (
            accounts is None
            or not aurora_connected
            or not storage_root
            or any(x is not None for x in (profile, reviews, history, assistant_config))
            or public_discovery_enabled
        ):
            raise ValueError("private_workspace_configuration_required")
        assistant_config = {"storage_root": storage(storage_root, principal)}
    if aurora_connected and not (profiles_enabled and aurora_enabled):
        raise ValueError("connected_aurora_requires_local_profiles")
    if aurora_enabled and (production_review or campaign_factory is not None):
        raise ValueError("aurora_requires_local_simulation")
    if profiles_enabled and (production_review or campaign_factory is not None):
        raise ValueError("profiles_require_local_simulation")
    from app.dashboard import personal

    url = engine.url
    local_personal = url.database == personal.NAME
    if local_personal:
        personal.require(
            type(accounts) is personal.LocalAccounts
            and principal != OPERATOR
            and principal in accounts.memberships
            and not production_review
            and not boards
            and not catalog
            and storage_root is not None
        )
        with engine.connect() as c:
            personal.require(personal.check(c, storage_root.parent) == principal)
            personal.require(storage_root.name == "documents")
    if (
        url.database
        not in (
            {"careerpilot_applications"}
            if production_review
            else {personal.NAME}
            if local_personal
            else {"careerpilot_test", "careerpilot_mvp_test"}
        )
        or url.host not in {"localhost", "127.0.0.1"}
        or url.get_backend_name() != "postgresql"
        or len(access_token) < 32
    ):
        raise ValueError("isolated_dashboard_database_required")
    sessions = sessionmaker(engine)
    with sessions.begin() as s:
        if s.scalar(text("select current_database()")) != url.database:
            raise ValueError("dashboard_database_mismatch")
        if not production_review:
            verify_database(s, scope)
        if production_review:
            from app.applications.production import check_database

            check_database(s)
            if s.scalar(text("SELECT version_num FROM alembic_version")) != "0005":
                raise ValueError("approved_product_migration_required")
            stopped = s.scalar(
                text("SELECT stopped FROM application_execution.control WHERE id='applications'")
            )
            if not stopped and campaign_factory is None:
                raise ValueError("production_stop_required_for_review_service")
            if campaign_factory is not None:
                from app.applications.production import BUDGET
                from app.campaigns.store import authority

                manifest, _ = authority(s, BUDGET, "discover", datetime.now(UTC))
                if manifest.mode != "production":
                    raise ValueError("production_campaign_authority_required")
            if not s.scalar(text("SELECT to_regclass('dashboard_local.planning_state')")):
                raise ValueError("approved_planning_schema_required")
        elif not local_personal:
            control(s)
            if s.get(CampaignBudget, "sandbox-mvp") is None:
                configure(s, "sandbox-mvp", Limits())
            bind(s, "sandbox-summer", "sandbox-mvp")
    app = FastAPI(title="CareerPilot local MVP", docs_url=None, redoc_url=None, openapi_url=None)
    cookie_token = secrets.token_urlsafe(32)
    expires = time.monotonic() + 12 * 3600
    origin = f"http://127.0.0.1:{port}"
    app.state.personal = local_personal
    app.state.principal = principal
    app.state.accounts = accounts
    app.state.connection_status = connection_status
    app.state.sessions = sessions
    app.state.public_discovery_enabled = public_discovery_enabled
    app.state.production_review = production_review
    if campaign_factory is not None and (
        not callable(campaign_factory)
        or not isinstance(campaign_trigger_key, str)
        or len(campaign_trigger_key) < 32
    ):
        raise ValueError("dedicated_campaign_trigger_credential_required")
    app.state.campaign_runtime = campaign_factory is not None
    app.state.mock_gmail = GmailAdapter(MockGmailTransport())
    if boards is not None and (
        not aurora_connected or public_discovery_enabled or production_review or campaign_factory
    ):
        raise ValueError("connected_isolated_board_host_required")
    app.state.boards = boards
    app.state.catalog = catalog if catalog is not None else []
    app.state.reviews = reviews if reviews is not None else []
    from app.dashboard.product import install

    install(app, sessions, engine, profile=profile, history=history)
    from app.assistant.api import install as install_assistant

    install_assistant(app, sessions, profile, assistant_config)
    if profiles_enabled:
        from app.profiles.api import install as install_profiles

        install_profiles(app, sessions, engine, profile)
    if campaign_factory is not None:
        from app.applications.production import BUDGET
        from app.campaigns.product_host import install_routes

        install_routes(
            app,
            sessions,
            BUDGET if production_review else "sandbox-mvp",
            lambda: campaign_factory(app, sessions),
        )
    from app.dashboard.independent import install as install_independent

    if not production_review and not local_personal:
        install_independent(app, sessions)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.headers.get("host") != f"127.0.0.1:{port}":
            return JSONResponse({"detail": "loopback_host_required"}, status_code=403)
        if request.method not in {"GET", "POST", "PUT"}:
            return JSONResponse({"detail": "method_not_allowed"}, status_code=405)
        if (
            request.url.path.startswith("/api/v2/")
            and request.method != "GET"
            and ("content-length" not in request.headers or "transfer-encoding" in request.headers)
        ):
            return JSONResponse({"detail": "bounded_request_required"}, status_code=413)
        length = request.headers.get("content-length", "0")
        maximum = (
            app.state.assistant_upload_limit
            if request.url.path == "/api/product/assistant/upload"
            or (profiles_enabled and request.url.path == "/api/v2/resumes")
            else 1_048_576
        )
        if not length.isdigit() or int(length) > maximum:
            return JSONResponse({"detail": "bounded_request_required"}, status_code=413)
        if request.method != "GET" and request.headers.get("origin") != origin:
            return JSONResponse({"detail": "same_origin_required"}, status_code=403)
        if request.url.path.startswith("/api/") or (
            aurora_enabled and (request.url.path == "/v2" or request.url.path.startswith("/v2/"))
        ):
            valid = secrets.compare_digest(request.cookies.get("cp_local", ""), cookie_token)
            machine = (
                campaign_factory is not None
                and request.url.path == "/api/workflows/autonomous-cycle"
                and secrets.compare_digest(
                    request.headers.get("x-campaign-key", ""), campaign_trigger_key
                )
            )
            from app.assistant.outreach_bridge import scoped_key

            workspace_machine = (
                campaign_factory is not None
                and request.method == "POST"
                and request.url.path
                in {
                    "/api/workflows/outreach-preview",
                    "/api/workflows/outreach-request",
                    "/api/workflows/outreach-prepare",
                }
                and secrets.compare_digest(
                    request.headers.get("x-workspace-key", ""), scoped_key(campaign_trigger_key)
                )
            )
            if (
                app.state.accounts is None
                and not machine
                and not workspace_machine
                and (not valid or time.monotonic() > expires)
            ):
                return JSONResponse({"detail": "local_login_required"}, status_code=401)
            if production_review and not (
                request.url.path == "/api/product"
                or request.url.path.startswith("/api/product/")
                or request.url.path == "/api/workflows"
                or request.url.path.startswith("/api/workflows/")
            ):
                return JSONResponse(
                    {"detail": "synthetic_route_unavailable_in_production_review"}, status_code=403
                )
        response = await guarded(request, call_next, app.state.accounts, principal)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; "
                "style-src 'self'; connect-src 'self'; img-src 'self'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    @app.exception_handler(ApplicationError)
    async def application_error(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_, exc):
        return JSONResponse({"detail": "invalid_request_schema"}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(_, exc):
        # Do not return SQL, credentials, private files or browser exceptions.
        return JSONResponse({"detail": "local_operation_failed_check_health"}, status_code=500)

    @app.post("/login")
    async def login(request: Request):
        nonlocal cookie_token, expires
        if app.state.accounts is not None:
            raise HTTPException(403, "host_session_required")
        if int(request.headers.get("content-length", "0")) > 1024:
            raise HTTPException(413, "login_too_large")
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("token"), str):
            raise HTTPException(401, "invalid_local_token")
        if not secrets.compare_digest(body["token"], access_token):
            raise HTTPException(401, "invalid_local_token")
        # The private bootstrap credential authenticates a new bounded session. A session
        # timeout must not permanently lock the operator out of a long-running campaign.
        cookie_token = secrets.token_urlsafe(32)
        expires = time.monotonic() + 12 * 3600
        response = JSONResponse({"mode": "local_simulation", "live_enabled": False})
        response.set_cookie(
            "cp_local", cookie_token, httponly=True, samesite="strict", max_age=43200
        )
        return response

    if aurora_enabled:
        from app.dashboard.aurora import install as install_aurora

        install_aurora(app, connected=aurora_connected)

    @app.get("/")
    def index():
        path = STATIC / ("workspace.html" if assistant_config is not None else "product.html")
        if profiles_enabled:
            from fastapi.responses import HTMLResponse

            link = '<a class="text-button" href="/api/v2/setup">My profile</a>'
            return HTMLResponse(
                path.read_text("utf-8").replace(
                    '<div class="top-actions">', '<div class="top-actions">' + link, 1
                )
            )
        return FileResponse(path)

    @app.get("/developer")
    def developer():
        return FileResponse(STATIC / "developer.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # These existing routers use only synthetic .invalid inputs and mandatory mock transports.
    def authorize():
        return None

    app.include_router(
        application_router(sessions, authorize, SheetsQueueAdapter(MockSheetsTransport())),
        prefix="/api",
    )
    app.include_router(budget_router(sessions, authorize), prefix="/api")
    app.include_router(
        communication_router(sessions, authorize, app.state.mock_gmail, MockNotifications()),
        prefix="/api",
    )

    @app.get("/api/overview")
    def overview():
        with sessions() as s:
            applications = [snapshot(a) for a in s.scalars(select(Application))]
            return {
                "mode": "isolated_local_mvp",
                "database": url.database,
                "revision": s.scalar(text("select version_num from public.alembic_version")),
                "browser_revision": s.scalar(
                    text("select version_num from browser_local.alembic_version")
                ),
                "applications": applications,
                "open_production_blockers": BLOCKERS,
                "production_outreach": "STOP preserved; not connected or rechecked",
                "production_capacity": None,
                "live_execution_enabled": False,
                "new_production_sources_enabled": False,
                "outreach": [view(r) for r in s.scalars(select(Outreach))],
                "responses": [
                    {
                        "message_id": r.message_id,
                        "application_id": r.application_id,
                        "classification": r.classification,
                        "simulated": True,
                    }
                    for r in s.scalars(select(IncomingCommunication))
                ],
                "notifications": [
                    {"id": r.id, "status": r.status, "payload": r.payload, "simulated": True}
                    for r in s.scalars(select(CommunicationNotification))
                ],
                "outbox": [
                    {
                        "id": r.id,
                        "destination": r.payload.get("_destination", "sheets"),
                        "delivered": r.delivered,
                        "result": r.payload.get("result"),
                    }
                    for r in s.scalars(select(QueueOutbox))
                ],
            }

    @app.get("/api/catalog")
    def jobs():
        return {
            "mode": "real_public_read_only",
            "jobs": app.state.catalog,
            "submission_authorized": False,
            "refresh_requires_bounded_authorization": True,
        }

    @app.get("/api/review-packages")
    def real_reviews():
        return {
            "packages": app.state.reviews,
            "scope": "private_read_only_review",
            "submission_authorized": False,
            "queue_publish_authorized": False,
        }

    @app.get("/api/worker")
    def worker():
        return status(sessions)

    @app.post("/api/worker/stop")
    def stop(body: Stop):
        with sessions.begin() as s:
            return set_stop(
                s,
                body.stopped,
                body.expected_generation,
                reason="operator_stop" if body.stopped else "local_test_resume",
            )

    @app.post("/api/worker/run")
    def run():
        result = run_once(sessions)
        return {"result": result, "published": publish(sessions), "simulated": True}

    @app.post("/api/worker/publish")
    def publication():
        return {"published": publish(sessions), "simulated": True}

    @app.post("/api/worker/reconcile/{job_id}")
    def reconciliation(job_id: str, body: Reconciliation):
        return reconcile(
            sessions, job_id, actor=Owner.MANUAL, expected_version=body.expected_version
        )

    @app.post("/api/worker/recover")
    def recovery():
        return {"result": recover(sessions), "simulated": True}

    @app.post("/api/prepare")
    def prepare_fixture(body: Prepare):
        event = "mvp:" + body.operation_id
        with sessions() as s:
            previous = s.get(ApplicationHistory, event)
            if previous:
                old = s.get(Application, previous.application_id)
                if old.title != f"Synthetic {body.family.upper()} internship ({body.portal})":
                    raise ApplicationError("idempotency_key_reused")
                return snapshot(old)
        data, preparation = scenario(datetime.now(UTC))
        data.candidate_ref = "sandbox-mvp-" + body.operation_id
        data.owner = Owner.CAREERPILOT
        data.title = f"Synthetic {body.family.upper()} internship ({body.portal})"
        preparation.bundle["candidate"]["candidate_ref"] = data.candidate_ref
        preparation.family = body.family
        preparation.resumes = [
            r.model_copy(update={"sha256": hashlib.sha256(resume_bytes(r.family)).hexdigest()})
            for r in preparation.resumes
        ]
        with LocalBrowser(body.portal) as browser:
            preparation.questions = questions_for(browser.schema())
        with sessions.begin() as s:
            state = create_application(s, data, event)
            for action, extra in [
                ("transition", {"target": "evaluating"}),
                ("prepare", {"preparation": preparation}),
            ]:
                state = execute(
                    s,
                    state["application_id"],
                    Command(
                        event_id=event + ":" + action,
                        expected_version=state["version"],
                        actor="careerpilot" if action == "prepare" else "manual",
                        action=action,
                        **extra,
                    ),
                )
            return state

    @app.get("/api/preview/{application_id}/{portal}")
    def preview(application_id: str, portal: Literal["greenhouse", "lever", "ashby"]):
        with sessions() as s:
            row = s.get(Application, application_id)
            if row is None or row.package is None:
                raise HTTPException(404, "prepared_application_required")
            package = Package.model_validate(row.package)
        with LocalBrowser(portal) as browser:
            return browser.package_preview(package)

    @app.post("/api/approve/{application_id}")
    def approve(application_id: str, body: Approval):
        rendered = preview(application_id, body.portal)
        if rendered["preview_sha256"] != body.preview_hash:
            raise HTTPException(409, "preview_changed_review_again")
        job_id = "browser:" + application_id.replace("-", "")
        with sessions.begin() as s:
            # Same exact request replay returns durable result, never another attempt.
            old = s.get(QueueOutbox, job_id)
            if old:
                req = old.payload["request"]
                previous_action = "local_mock_submit" if req["mock_approval"] else "preview"
                if (
                    req["package_hash"] != body.package_hash
                    or req["preview_hash"] != body.preview_hash
                    or previous_action != body.action
                ):
                    raise ApplicationError("idempotency_key_reused")
                return {"job_id": job_id, "state": old.payload["state"], "replayed": True}
            state = execute(
                s,
                application_id,
                Command(
                    event_id=job_id + ":approve",
                    expected_version=body.expected_version,
                    actor="manual",
                    action="approve",
                    package_hash=body.package_hash,
                ),
                outbox_destination="browser.audit",
            )
            mock = None
            if body.action == "local_mock_submit":
                mock = MockApproval(
                    action=body.action,
                    application_id=application_id,
                    package_hash=body.package_hash,
                    preview_hash=body.preview_hash,
                    portal=body.portal,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                ).model_dump(mode="json")
            queued = enqueue(
                s,
                application_id,
                state["version"],
                body.package_hash,
                rendered,
                body.preview_hash,
                job_id,
                mock_approval=mock,
            )
            return {"job_id": job_id, "state": queued["state"], "replayed": False}

    protect_transactions(sessions, scope)
    return app
