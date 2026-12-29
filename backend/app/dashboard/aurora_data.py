"""Narrow simulation-only reads and versioned bookmarks for the authenticated Vue client."""

from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.campaigns.prospects import normalized_company
from app.dashboard.aurora_discovery import (
    Filters,
    SearchChange,
    change_search,
    filter_rows,
    sort_key,
)
from app.dashboard.aurora_home import details, home, revisions
from app.dashboard.aurora_tracking import Move, enrich, move
from app.dashboard.product import mutate
from app.models import Application
from app.opportunities.projections import project_catalog
from app.opportunities.schemas import OpportunityQuery, SavedState
from app.opportunities.search import matching_for, query_projected, recommendation_conflicts
from app.profiles.api import PrivateRoute
from app.profiles.search import contains, evaluate
from app.profiles.store import active
from app.repositories.planning import PlanningState


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1)
    profileVersion: int | None = Field(ge=1)


class Lookup(Version):
    filters: Filters = Field(default_factory=Filters)
    scope: Literal["active", "saved"] = "active"
    text: str = Field(default="", max_length=500)
    mode: Literal["", "remote", "onsite", "hybrid"] = ""
    page: int = Field(default=1, ge=1, le=100000)


class Bookmark(Version):
    key: str = Field(pattern="^[a-f0-9]{64}$")
    saved: bool


def calendar(records, now, zone):
    """Only recorded, timezone-aware events. Application status is never a meeting."""
    events = {}
    today = now.astimezone(zone).date()
    for record in records:
        if record.get("kind") not in {"deadline", "interview", "assessment"}:
            continue
        if not record.get("id") or not record.get("title"):
            raise ValueError("invalid_calendar_record")
        instant = datetime.fromisoformat(record["at"])
        if instant.tzinfo is None:
            raise ValueError("missing_timezone")
        date = instant.astimezone(zone).date()
        if date >= today:
            events[record["id"]] = {
                "id": record["id"],
                "title": record["title"],
                "kind": record["kind"],
                "at": instant.astimezone(UTC).isoformat(),
                "today": date == today,
            }
    return sorted(events.values(), key=lambda e: e["at"])


def activity(data, applications, now, zone):
    events = calendar(data.get("deadlines", []), now, zone)
    today = [e for e in events if e["today"]]
    tasks = {}
    linked = set()
    cases = []
    for row in applications:
        linked.add((row.job_key, row.campaign_ref))
        cases.append(
            {
                "id": row.id,
                "company": row.company,
                "title": row.title,
                "status": row.status,
                "at": row.updated_at.isoformat(),
            }
        )
        if row.status == "needs_verification":
            kind = "reconciliation"
        elif row.next_action == "new_exact_approval_required" or (
            row.status == "prepared"
            and row.package_hash
            and row.approved_hash != row.package_hash
            and not row.blockers
        ):
            kind = "approval"
        elif row.status == "needs_information" or (
            row.status == "prepared" and (row.blockers or not row.package_hash)
        ):
            kind = "confirmation"
        else:
            continue
        tasks["application-" + row.id] = (kind, row.title, row.company)
    for package in data.get("packages", []):
        if (
            package.get("stage") == "awaiting_confirmation"
            and package.get("kind") == "real_opportunity_local_preparation"
            and (package["job_key"], package["track"]) not in linked
        ):
            tasks["package-" + package["package_hash"]] = (
                "confirmation",
                package["title"],
                package["company"],
            )
    for draft in data.get("writing", []):
        if draft.get("requires_review") is True and draft.get("external_action") is False:
            tasks["writing-" + draft["id"]] = ("draft", draft["title"], draft["company"])
    from app.workbench.drafts import pending_reviews

    for key, draft in pending_reviews(data.get("workbench", {})).items():
        tasks["desk-" + key] = ("draft", draft["subject"], draft["company"])
    actions = [{"id": key, "kind": k, "title": t, "company": c} for key, (k, t, c) in tasks.items()]
    return {
        "events": events,
        "actions": actions,
        "applications": cases,
        "counts": {
            "interviews": sum(e["kind"] == "interview" for e in today),
            "deadlines": sum(e["kind"] == "deadline" for e in today),
            "assessments": sum(e["kind"] == "assessment" for e in today),
            "scheduled": len(today),
            "approvals": sum(a["kind"] == "approval" for a in actions),
            "drafts": sum(a["kind"] == "draft" for a in actions),
            "outstanding": len(actions),
        },
    }


def cases(s):
    # Never return packages, consent, responses, raw blockers or contact information.
    a = Application
    kind = a.package["kind"].as_string()
    return s.execute(
        select(
            a.id,
            a.version,
            a.created_at,
            a.owner,
            a.submitted_at,
            kind.label("kind"),
            a.package["resume"]["version"].as_string().label("resume_version"),
            a.job_key,
            a.campaign_ref,
            a.title,
            a.company,
            a.status,
            a.updated_at,
            a.next_action,
            a.approved_hash,
            a.blockers,
            a.package["package_hash"].as_string().label("package_hash"),
        )
        .where(a.mode == "assisted", kind.is_distinct_from("synthetic_demo"))
        .order_by(a.updated_at.desc(), a.id)
    ).all()


def catalogue(app, data=None, session=None):
    from app.workbench.common import history
    from app.workbench.discovery import monitored

    if data is None:
        data = history(app)
    base = [j for j in app.state.catalog if not j.get("is_fixture")] + monitored(
        data.get("workbench", {})
    )
    access = getattr(app.state, "boards", None)
    if not access:
        return base
    from app.workbench.board_data import project

    if session is not None:
        return project(session, access, base)
    with app.state.sessions() as s:
        return project(s, access, base)


def profile_facts(view, kind):
    return (
        [f.value for f in view.facts if f.kind == kind and active(f) and f.source != "demo"]
        if view
        else []
    )


def opportunities(catalog, data, view, now, query, filters, statuses, *, contacts=None):
    """Share the established workspace ranking and personal preference admission rules."""
    from app.opportunities.identity import legacy_key
    from app.workbench.common import confirmed
    from app.workbench.planner import discovery_spec
    from app.workbench.ranking import rank

    spec = discovery_spec(query.text) if query.scope == "active" and query.text else None
    state = SavedState.from_data(data)
    unique = {}
    for job in project_catalog(catalog, read_only=True):
        unique.setdefault(job["key"], job)
    rows = list(unique.values())
    for row in rows:
        if row.get("work_mode") == "on-site":
            row["work_mode"] = "onsite"
    registry = {
        normalized_company(c["name"]): c
        for c in data.get("company_prospects", [])
        if isinstance(c, dict) and c.get("name")
    }
    all_rows = rows
    if query.scope == "active":
        rows = [j for j in rows if not (j.get("source_label") and j.get("closed"))]
    if query.scope == "active" and filters.eligibility != "ineligible":
        rows = [j for j in rows if not recommendation_conflicts(j, query.track)]
    if view and query.scope == "active" and not spec:

        def admitted(j):
            match = evaluate(j, view.preferences, registry.get(normalized_company(j["company"])))
            return match and match[0] == "matches"

        selected = [j for j in rows if admitted(j)]
    else:
        selected = rows
    if filters.model_fields_set:
        selected = filter_rows(selected, filters, query.track, state.saved, now, statuses)
    order = sort_key(filters.sort)
    if spec:
        query = query.model_copy(update={"text": ""})
        pool = query_projected(
            selected, query.model_copy(update={"page_size": None, "page": 1}), state=state, now=now
        ).items
        keys = {j["key"] for j in pool}
        ranked = rank(
            [j for j in catalog if legacy_key(j) in keys],
            spec,
            confirmed(view),
            now,
            contacts,
            view=view,
            track=query.track,
        )
        positions = {j["key"]: i for i, j in enumerate(ranked["matches"])}
        selected = [j for j in pool if j["key"] in positions]
        if filters.sort == "rank":

            def order(j):
                return positions[j["key"]]

    result = query_projected(selected, query, state=state, now=now, order_by=order)
    skills = profile_facts(view, "skill")
    items = []
    for j in result.items:
        match = matching_for(j, query.track) or {}
        description = j.get("description") or ""
        items.append(
            {
                "id": j["key"],
                "company": j["company"],
                "title": j["title"],
                "location": j.get("location") or "",
                "mode": {
                    "remote": "Remote",
                    "onsite": "On-site",
                    "on-site": "On-site",
                    "hybrid": "Hybrid",
                }.get(j.get("work_mode"), ""),
                "match": match.get("alignment_score"),
                "summary": description[:12000],
                "skills": [v for v in skills if contains(j["title"] + " " + description, [v])],
                "observedAt": j.get("observed_at"),
                **(
                    dict(
                        boardLabel=j["source_label"],
                        boardRecorded=j["is_fixture"],
                        boardLink=None if j.get("aggregator") else j.get("source_link"),
                        publishedAt=j.get("posted_at"),
                    )
                    if j.get("source_label")
                    else {}
                ),
                **details(j, match, query.track, now),
                **(
                    dict(
                        route="FreeHire lead · verify with employer",
                        upstream=j.get("upstream"),
                        employerUrlProvided=j["original_available"],
                    )
                    if j.get("aggregator")
                    else {}
                ),
            }
        )
    page = {"items": items, "total": result.total, "page": result.page, "pages": result.pages}
    saved = sorted(
        {
            j["key"]
            for j in all_rows
            if j.get("relevant") and j["key"] in state.saved and j["key"] not in state.dismissed
        }
    )
    return page, saved, {j["key"]: j["company"] + " · " + j["title"] for j in all_rows}


def install(app):
    from app.dashboard import view_inputs

    router = APIRouter(prefix="/api/v2/aurora", route_class=PrivateRoute)
    view_inputs.install(router)
    profiles = app.state.profiles
    sessions = app.state.sessions

    def snapshot(body=None):
        with sessions() as s:
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            from app.workbench import agenda as diary

            now = diary.now_for(app) if diary.enabled() else datetime.now(UTC)
            view = profiles.read_in(s)
            if view and view.onboarding.origin == "demo":
                view = None
            state_rows = {
                r.id: r
                for r in s.scalars(
                    select(PlanningState).where(
                        PlanningState.id.in_(("operator", "automation-history"))
                    )
                )
            }
            row = state_rows.get("operator")
            contacts = (
                state_rows["automation-history"].data
                if "automation-history" in state_rows
                else None
            )
            version, data = (row.version, row.data) if row else (1, {})
            profile_version = view.version if view else None
            if body and (version, profile_version) != (body.version, body.profileVersion):
                raise HTTPException(409, "stale_workspace")
            statuses = {}
            if body and body.filters.status:
                statuses = {a.job_key: a.status for a in cases(s)}
            if not body:
                applications = cases(s)
                zone = ZoneInfo((view.timezone if view else None) or "UTC")
                agenda = activity(data, applications, now, zone)
                enrich(s, agenda, applications)
                history = revisions(s, profiles) if view else []
            catalog = catalogue(app, data, s)
            if not body and diary.enabled():
                diary.project(agenda, data, catalog, now, zone)
                from app.workbench import reporting

                if reporting.enabled():
                    agenda["report"] = reporting.brief(
                        reporting.latest(app, s, data, view, catalog, now=now, totals_only=True)
                    )
        filters = body.filters if body else Filters()
        query = OpportunityQuery(
            role=filters.role,
            company=filters.company,
            location=filters.location,
            stipend=filters.stipend,
            duration=filters.duration,
            view="workspace",
            track=filters.track or (view.preferences.track if view else None) or "summer_2027",
            scope=body.scope if body else "active",
            text=body.text if body else "",
            work_mode=body.mode if body else "",
            page=body.page if body else 1,
            page_size=8 if body else 3,
        )
        page, saved, titles = opportunities(
            catalog, data, view, now, query, filters, statuses, contacts=contacts
        )
        if body:
            return page

        return {
            "source": "local",
            "localAssistant": True,
            "outreach": dict(
                enabled=review.enabled(),
                roles=[
                    dict(
                        key=k,
                        role=v["roleKey"],
                        company=v["company"],
                        status=v["status"],
                        **(
                            {"tracking": review.tracking(v)}
                            if v.get("accepted") and v.get("simulation")
                            else {}
                        ),
                    )
                    for k, v in review.reviews(data.get("workbench", {})).items()
                ]
                if review.enabled()
                else [],
            ),
            "boardAccess": bool(getattr(app.state, "boards", None)),
            "boardWarnings": len(data.get("boardWarnings", [])),
            "asOf": now.isoformat(),
            "timezone": zone.key,
            "name": next(iter(profile_facts(view, "full_name")), None),
            "version": version,
            "profileVersion": profile_version,
            "revision": view.revision if view else None,
            "step": view.onboarding.step if view else None,
            "complete": view.onboarding.completed if view else False,
            "saved": saved,
            "searches": data.get("aurora_searches", []),
            "planningStopped": data.get("planning_stopped", True),
            "activeResume": next(
                (
                    r.version
                    for r in view.resumes
                    if r.document_id == data.get("assistant", {}).get("base_id")
                ),
                None,
            )
            if view
            else None,
            "roles": page["items"],
            "total": page["total"],
            "track": query.track,
            **agenda,
            "completion": view.completeness.percent if view else None,
            **home(data, agenda, history, now, titles),
        }

    @router.get("")
    def overview():
        return snapshot()

    @router.post("/search")
    def lookup(body: Lookup):
        return snapshot(body)

    @router.post("/stage")
    def stage(body: Move):
        with sessions.begin() as s:
            return move(s, body)

    @router.post("/companies")
    def companies(body: Lookup):
        from app.dashboard.aurora_discovery import directory

        with sessions() as s:
            row = s.get(PlanningState, "operator")
            data = row.data if row else {}
            return directory(
                s,
                catalogue(app, data),
                cases(s),
                body.text,
                body.page,
                data.get("workbench", {}).get("companies", {}),
            )

    @router.put("/searches")
    def searches(body: SearchChange):
        with sessions.begin() as s:
            view = profiles.read_in(s)
            if (
                view.version if view and view.onboarding.origin != "demo" else None
            ) != body.profileVersion:
                raise HTTPException(409, "stale_workspace")
            return change_search(s, body)

    @router.put("/bookmark")
    def bookmark(body: Bookmark):
        with sessions.begin() as s:
            view = profiles.read_in(s)
            revision = view.version if view and view.onboarding.origin != "demo" else None
            if revision != body.profileVersion:
                raise HTTPException(409, "stale_workspace")
            try:
                result = mutate(
                    s,
                    "save" if body.saved else "unsave",
                    body.version,
                    {"key": body.key},
                    catalogue(app),
                    [],
                    {},
                    allow_unsave=True,
                )
            except ValueError:
                raise HTTPException(409, "stale_workspace") from None
            return {
                "version": result["version"],
                "key": body.key,
                "saved": body.key in result["saved"],
            }

    from app.dashboard.aurora_assistant import install as install_chat

    install_chat(router, app, snapshot, catalogue)
    from app.workbench.discovery import install as install_sources

    install_sources(router, app)
    from app.workbench.boards import install as install_boards

    install_boards(router, app)
    from app.workbench.ranking import install as install_ranking

    install_ranking(router, app)
    from app.workbench import review
    from app.workbench.drafts import install as install_drafts

    install_drafts(router, app)
    review.install(router, app)
    from app.workbench.studio import install as install_studio

    install_studio(router, app)
    from app.workbench.worker import install as install_worker

    install_worker(router, app)
    from app.workbench.rules import install as install_rules

    install_rules(router, app)
    from app.workbench.insights import install as install_insights

    install_insights(router, app)
    from app.workbench.health import install as install_health

    install_health(router, app)
    import os

    app.state.local_referrals = os.getenv("CAREERPILOT_LOCAL_REFERRALS") == "1"
    if app.state.local_referrals:
        from app.workbench.referrals import install as install_referrals

        install_referrals(router, app)
    app.include_router(router)
