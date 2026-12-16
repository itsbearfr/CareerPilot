import logging
import secrets
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.adapters.base import SourceError
from app.adapters.registry import AdapterRegistry
from app.applications.api import router as application_router
from app.applications.budget_api import router as budget_router
from app.core.config import Settings
from app.core.logging import configure_logging
from app.integrations.gmail_sandbox import GmailAdapter, MockGmailTransport
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from app.matching.engine import match
from app.matching.schemas import MatchRequest, MatchResult
from app.models import DiscoveryRun, Job
from app.outreach.api import router as communication_router
from app.outreach.notifications import MockNotifications
from app.repositories.jobs import BusySource, CoolingDown
from app.schemas import DiscoveryRequest, DiscoveryResponse, JobResponse
from app.services.discovery import discover

header = APIKeyHeader(name="X-API-Key", auto_error=False)


def create_app(
    settings: Settings | None = None, engine=None, adapter=None, queue_adapter=None
) -> FastAPI:
    settings = settings or Settings()
    sources = settings.sources()
    engine = engine or create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
    )
    sessions = sessionmaker(engine)
    client = httpx.Client(
        timeout=settings.request_timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "CareerPilot/0.1"},
    )
    adapter = adapter or AdapterRegistry(settings, client)
    queue_adapter = queue_adapter or SheetsQueueAdapter(MockSheetsTransport())
    gmail = GmailAdapter(MockGmailTransport())
    configure_logging()

    @asynccontextmanager
    async def lifespan(app):
        yield
        client.close()
        queue_adapter.close()
        gmail.close()
        engine.dispose()

    app = FastAPI(title="CareerPilot Discovery", version="0.1.0", lifespan=lifespan)

    def authorize(key: str | None = Depends(header)):
        if key is None or not secrets.compare_digest(
            key.encode(), settings.discovery_api_key.get_secret_value().encode()
        ):
            raise HTTPException(status_code=401, detail="Valid X-API-Key required")

    app.include_router(application_router(sessions, authorize, queue_adapter))
    app.include_router(budget_router(sessions, authorize))
    app.include_router(communication_router(sessions, authorize, gmail, MockNotifications()))

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request, exc):
        logging.getLogger("careerpilot").error(
            "database_operation_failed",
            extra={
                "request_id": request.state.request_id,
            },
        )
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # FastAPI's default includes rejected input, which can contain candidate PII.
        return JSONResponse(status_code=422, content={"detail": "Invalid request schema"})

    @app.get("/health")
    def health():
        return {"status": "ok", "dry_run": settings.dry_run}

    @app.get("/ready")
    def ready():
        with engine.connect() as connection:
            connection.execute(text("SELECT id FROM jobs LIMIT 0"))
            version = connection.scalar(text("SELECT version_num FROM alembic_version"))
            if version != "0005":
                raise HTTPException(status_code=503, detail="Migration required")
        return {"status": "ready", "database": "postgresql"}

    @app.get("/sources", dependencies=[Depends(authorize)])
    def list_sources():
        return list(sources.values())

    @app.post("/matching/preview", response_model=MatchResult, dependencies=[Depends(authorize)])
    def matching_preview(body: MatchRequest):
        # Stateless preview of caller-supplied facts. Private CLI additionally verifies
        # local OAuth snapshot provenance. This endpoint never writes or calls an LLM.
        return match(body)

    @app.post("/discovery", response_model=DiscoveryResponse, dependencies=[Depends(authorize)])
    def discovery(body: DiscoveryRequest):
        source = sources.get(body.source_id)
        if source is None:
            raise HTTPException(status_code=404, detail="Unknown configured source")
        try:
            return discover(source, adapter, sessions, settings)
        except BusySource:
            raise HTTPException(status_code=409, detail="Source already processing") from None
        except CoolingDown:
            raise HTTPException(status_code=429, detail="Source cooldown active") from None
        except SourceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @app.get("/jobs", response_model=list[JobResponse], dependencies=[Depends(authorize)])
    def list_jobs(
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        is_fixture: bool | None = None,
    ):
        statement = select(Job).order_by(Job.id).offset(offset).limit(limit)
        if is_fixture is not None:
            statement = statement.where(Job.is_fixture == is_fixture)
        with sessions() as session:
            return [JobResponse.model_validate(job) for job in session.scalars(statement)]

    @app.get("/discovery/runs/{run_id}/evidence", dependencies=[Depends(authorize)])
    def source_evidence(run_id: str):
        with sessions() as session:
            run = session.get(DiscoveryRun, run_id)
            if run is None:
                raise HTTPException(status_code=404, detail="Unknown discovery run")
            return {
                "run_id": run.id,
                "source_id": run.source_id,
                "status": run.status,
                "finished_at": run.finished_at,
                "error_code": run.error_code,
                "evidence": run.counts.get("source_evidence", {}),
                "duplicate_reviews": run.counts.get("duplicate_reviews", []),
            }

    return app
