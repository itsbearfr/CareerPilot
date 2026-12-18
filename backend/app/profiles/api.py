"""Single-operator routes mounted only on the authenticated disposable dashboard."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.profiles import schemas as m
from app.profiles.database import ready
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

    app.include_router(router)
