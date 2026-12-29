"""Single-operator routes mounted only on the authenticated disposable dashboard."""

from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.profiles import schemas as m
from app.profiles.advice import Advice, Preview, preview
from app.profiles.database import ready
from app.profiles.documents import upload
from app.profiles.migration import Backfill
from app.profiles.search import Page, Search, for_chat, search
from app.profiles.store import Conflict, Profiles


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        serve = super().get_route_handler()

        async def safe(request):
            try:
                return await serve(request)
            except Conflict as exc:
                raise HTTPException(409, str(exc)) from None
            except (RequestValidationError, ValidationError):
                raise HTTPException(422, "invalid_profile_input") from None
            except HTTPException:
                raise
            except Exception:
                # Database exceptions, parsed input, paths and document text stay private.
                raise HTTPException(500, "profile_operation_failed") from None

        return safe


def install(app, sessions, engine, projection):
    ready(engine)
    profiles = Profiles(sessions)
    backfill = Backfill(profiles, projection)
    router = APIRouter(prefix="/api/v2", route_class=PrivateRoute)
    app.state.profiles = profiles
    app.state.assistant.local_search = lambda catalog: for_chat(profiles, catalog)

    def current():
        value = profiles.read()
        if not value:
            raise Conflict("profile_missing")
        return value

    @router.get("/profile")
    def get_profile() -> m.View | None:
        return profiles.read()

    @router.post("/profile")
    def create(body: m.New) -> m.View:
        return profiles.create(body)

    @router.put("/profile")
    def change(body: m.Edit) -> m.View:
        return profiles.change(body)

    @router.post("/profile/review")
    def review(body: m.Review) -> m.View:
        return profiles.change(body)

    @router.get("/profile/evidence")
    def evidence() -> list[m.Fact]:
        return [f for f in current().facts if f.status == "verified"]

    @router.get("/profile/completeness")
    def completeness() -> m.Completeness:
        return current().completeness

    @router.get("/profile/versions")
    def history() -> list[m.Version]:
        return profiles.history()

    @router.get("/profile/compare")
    def compare(first: int = Query(ge=1), second: int = Query(ge=1)) -> m.Comparison:
        return profiles.compare(first, second)

    @router.post("/profile/restore")
    def restore(body: m.Restore) -> m.View:
        return profiles.change(body)

    @router.get("/profile/skills")
    def skills() -> list[m.Fact]:
        return [f for f in current().facts if f.kind == "skill"]

    @router.get("/profile/projects")
    def projects() -> list[m.Fact]:
        return [f for f in current().facts if f.kind == "project"]

    @router.get("/preferences")
    def get_preferences() -> m.Preferences:
        return current().preferences

    @router.put("/preferences")
    def preferences(body: m.SetPreferences) -> m.View:
        return profiles.change(body)

    @router.get("/preferences/versions")
    def preference_versions() -> list[m.PreferenceVersion]:
        return profiles.history(preferences=True)

    @router.get("/availability")
    def get_windows() -> list[m.Window]:
        return current().windows

    @router.put("/availability")
    def availability(body: m.SetWindows) -> m.View:
        return profiles.change(body)

    @router.get("/onboarding")
    def progress() -> m.Progress:
        return current().onboarding

    @router.post("/onboarding")
    def advance(body: m.Advance) -> m.View:
        return profiles.change(body)

    @router.post("/migration")
    def migrate(body: m.ImportRequest) -> m.Migration:
        return backfill.run(body)

    @router.get("/legacy")
    def legacy() -> m.Snapshot | None:
        report, plan = backfill.preview()
        return plan[0] if report.state in {"ready", "pending"} else None

    @router.post("/search")
    def matches(body: Search) -> Page:
        app.state.refresh_catalog()
        return search(profiles, app.state.catalog, body)

    @router.get("/setup")
    def setup():
        return FileResponse(Path(__file__).with_name("setup.html"))

    @router.post("/resumes")
    async def resume(request: Request, expected_version: int = Query(ge=1)) -> m.View:
        limit = app.state.assistant_upload_limit
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                raise HTTPException(413, "document_size_limit")
            data.extend(chunk)
        name = unquote(request.headers.get("x-document-name", ""))
        return await run_in_threadpool(
            upload,
            profiles,
            app.state.assistant,
            m.Write(expected_version=expected_version),
            bytes(data),
            name,
        )

    @router.post("/preview")
    def preparation(body: Preview) -> Advice:
        from app.dashboard.product import prepare

        return preview(
            current(), body, app.state.catalog, projection or {}, app.state.reviews, prepare
        )

    @router.get("/readiness")
    def readiness() -> m.Readiness:
        from app.profiles.connections import snapshot

        connections = snapshot(app)
        return m.Readiness(
            connections=connections,
            gmail_connected=any(
                state == "available"
                for name, state in connections.items()
                if name.startswith("gmail_")
            ),
            approved_projection=bool(projection and projection.get("candidate")),
            model_available=app.state.assistant.intelligence.provider is not None,
            upload_limit=app.state.assistant_upload_limit,
            listings=len(app.state.catalog),
        )

    app.include_router(router)
