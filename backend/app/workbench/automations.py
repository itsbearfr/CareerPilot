"""Owner-scoped immutable definitions. No schedule registration or execution."""

from copy import deepcopy
from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field

from app.dashboard.ownership import revalidate
from app.repositories.planning import PlanningState, state
from app.workbench import recipe
from app.workbench.common import Strict, clock
from app.workbench.planner import fingerprint
from app.workbench.projection import select_items

BOOK = "automation-v2"


def now_for(app):
    return getattr(app.state, "automation_clock", clock)()


def require(ok, msg="reload_rule"):
    if not ok:
        raise HTTPException(409, msg)


def guard():
    if not recipe.enabled():
        raise HTTPException(404)
    return revalidate()


def read(s):
    row = s.get(PlanningState, BOOK)
    owner = guard()
    if not row:
        return dict(owner=owner, rules={}, previews={})
    require(row.data["owner"] == owner)
    return deepcopy(row.data)


def write(s, book):
    require(guard() == book["owner"])
    row = s.get(PlanningState, BOOK)
    if row:
        row.data = book
        row.version += 1
    else:
        s.add(PlanningState(id=BOOK, data=book, version=1))


class Command(Strict):
    action: Literal["compile", "preview", "save", "pause", "resume", "cancel"]
    prompt: str = Field("", max_length=1500)
    uid: str = Field("", pattern="^([a-f0-9]{32})?$")
    version: int = Field(0, ge=0)
    name: str = Field("Morning review", min_length=1, max_length=60, pattern=r"^[\w '()-]+$")
    rule: recipe.Schedule | None = None
    restore: int = Field(0, ge=0)
    stamp: str = Field("", max_length=64)


def display(saved, now):
    head = saved["versions"][-1]
    plan = recipe.Schedule.model_validate(head["rule"])
    end = datetime.fromisoformat(head["expires"])
    return dict(
        **saved,
        summary=plan.summary(),
        expired=now >= end,
        upcoming=recipe.upcoming(plan, now, end)
        if now < end and saved["status"] != "cancelled"
        else [],
    )


def update(app, s, row, book, body):
    saved = book["rules"].get(body.uid)
    require(
        (not body.uid and not body.version)
        or (saved and saved["version"] == body.version and saved["status"] != "cancelled")
    )
    now = now_for(app)
    if body.action in {"pause", "resume", "cancel"}:
        require(
            saved
            and (
                body.action == "cancel"
                or (body.action == "resume") == (saved["status"] == "paused")
            )
        )
        saved.update(
            status=dict(pause="paused", resume="inactive", cancel="cancelled")[body.action],
            version=saved["version"] + 1,
        )
    else:
        plan = body.rule
        if body.restore:
            require(
                saved
                and body.restore <= len(saved["versions"])
                and plan
                and plan.model_dump() == saved["versions"][body.restore - 1]["rule"]
            )
        require(plan and not plan.pending, "clarify_request")
        earlier = book["previews"].get(body.stamp, {})
        when = (
            now
            if body.action == "preview"
            else datetime.fromisoformat(earlier.get("asOf", now.isoformat()))
        )
        require(timedelta(0) <= now - when < timedelta(minutes=5), "preview_expired")
        info, _, binding = select_items(app, s, row, plan, now)
        stamp = fingerprint(
            [book["owner"], body.model_dump(exclude={"action", "stamp"}), binding, when.isoformat()]
        )
        expires = now + timedelta(days=plan.expires_days)
        if body.action == "preview":
            book["previews"][stamp] = dict(asOf=when.isoformat(), uid=body.uid)
            book["previews"] = dict(list(book["previews"].items())[-24:])
            return dict(
                **recipe.describe(plan),
                **info,
                stamp=stamp,
                asOf=now.isoformat(),
                upcoming=recipe.upcoming(plan, now, expires),
            )
        require(earlier and stamp == body.stamp, "preview_required")
        del book["previews"][stamp]
        if not saved:
            require(len(book["rules"]) < 50, "rule_limit")
            uid = uuid4().hex
            saved = dict(uid=uid, version=0, versions=[], audit=[])
            book["rules"][uid] = saved
        versions = saved["versions"]
        require(len(versions) < 50, "revision_limit")
        versions.append(
            dict(
                revision=len(versions) + 1,
                rule=plan.model_dump(),
                name=body.name,
                created=now.isoformat(),
                expires=expires.isoformat(),
                restored=body.restore,
                inputs=binding,
            )
        )
        saved.update(status="inactive", version=saved["version"] + 1)
    saved["audit"].append(
        dict(at=now.isoformat(), event=body.action, revision=len(saved["versions"]))
    )
    saved["audit"] = saved["audit"][-200:]
    return display(saved, now)


def install(router, app):
    from app.workbench import occurrences

    occurrences.install(router, app)

    @router.get("/automations")
    def index():
        guard()
        with app.state.sessions() as s:
            book = read(s)
            now = now_for(app)
            return dict(
                templates=recipe.templates(),
                rules=[display(r, now) for r in book["rules"].values()],
                asOf=now.isoformat(),
                scheduled=False,
                reports=not recipe.blocked("analytics"),
                practice=not recipe.blocked("interview"),
                simulation=bool(getattr(app.state, "automation_lab", None)),
                runs=occurrences.history(app, s, book),
                previews=len(book["previews"]),
            )

    @router.post("/automations")
    def change(body: Command):
        guard()
        if body.action == "compile":
            return (
                recipe.propose(body.prompt, body.rule.model_dump() if body.rule else None)
                if body.prompt
                else recipe.describe(body.rule)
                if body.rule
                else recipe.propose("")
            )
        with app.state.sessions.begin() as s:
            row = state(s)
            book = read(s)
            result = update(app, s, row, book, body)
            write(s, book)
            return result
