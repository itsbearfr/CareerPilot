"""Dedicated loopback FastAPI boundary. No dashboard cookie or campaign-key fallback."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from secrets import compare_digest
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import select

from app.dashboard import ownership
from app.repositories.planning import PlanningState, state
from app.workbench import automations as rules
from app.workbench import job_queue as queue
from app.workbench import jobs, recipe, worker
from app.workbench.automations import now_for, require
from app.workbench.common import Strict, clock
from app.workbench.planner import fingerprint
from app.workbench.simulation import Rehearsal

PATH = "/api/workflows/automation-occurrence"
PREFIX = "automation:"
WINDOW = timedelta(minutes=15)


def supports(step):
    return step in {
        "find",
        "digest",
        "draft",
        "cv",
        "interview",
        "analytics",
    } and not recipe.blocked(step)


class Event(Strict):
    uid: str = Field(pattern="^[a-f0-9]{32}$")
    revision: int = Field(ge=1, le=50)
    at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(Z|[+-]\d\d:\d\d)$")


def instant(event):
    try:
        return datetime.fromisoformat(event.at).astimezone(UTC)
    except (ValueError, OverflowError):
        raise HTTPException(422, "bad_instant") from None


def on_slot(plan, at):
    local = at.astimezone(ZoneInfo(plan.zone))
    return (
        local.weekday() in plan.days
        and not local.fold
        and not local.second
        and (local.hour, local.minute) == (plan.hour, plan.minute)
    )


def verify(app, s):
    owner = rules.guard()
    lab = getattr(app.state, "automation_lab", None)
    if (
        type(lab) is not Rehearsal
        or jobs.mode() == "disabled"
        or getattr(app.state, "outreach_rehearsal", None) is not None
    ):
        raise HTTPException(404, "rehearsal_unavailable")
    lab.verify(s, owner)
    require(lab.now == now_for(app) and lab.now.tzinfo is not None, "clock_unavailable")
    return owner


@contextmanager
def member(app, grant):
    if (
        app.state.accounts is not grant.accounts
        or app.state.principal != grant.user
        or grant.verify() != ownership.namespace(app.state.principal)
    ):
        raise PermissionError
    token = ownership._current.set(grant)
    try:
        yield
        grant.verify()
    finally:
        ownership._current.reset(token)


def authorize_operation(app):
    # The separate machine host never enters the browser route middleware.
    grant = ownership._current.get()
    if grant is None:
        if app.state.principal == ownership.OPERATOR and app.state.accounts is None:
            return
        raise PermissionError("workspace_unavailable")
    grant.verify()
    permits = getattr(grant.accounts, "permits", None)
    if permits and not permits(grant.session, "/api/v2/aurora/automations", "POST"):
        raise PermissionError("workspace_unavailable")


def eligible_fixture(app, grant, uid, version):
    """A trusted fixture transition, never mounted as an HTTP action."""
    with member(app, grant), app.state.sessions.begin() as s:
        authorize_operation(app)
        state(s)
        verify(app, s)
        book = rules.read(s)
        saved = book["rules"][uid]
        head = saved["versions"][-1]
        require(saved["version"] == version and saved["status"] == "inactive")
        at = now_for(app)
        require(
            datetime.fromisoformat(head["created"]) <= at < datetime.fromisoformat(head["expires"])
        )
        require(supports(head["rule"]["steps"][-1]), "unsupported_step")
        saved.update(status="test eligible", version=version + 1, effective=at.isoformat())
        saved["audit"].append(
            dict(at=at.isoformat(), event="test eligible", revision=head["revision"])
        )
        rules.write(s, book)


def slot(run):
    return "a10-" + run[:26]


def fetch(s, run):
    row = s.get(PlanningState, slot(run))
    require(row and row.data["id"] == run and row.data["owner"] == rules.guard(), "run_unavailable")
    return row


def current(app, s, book, event, manual):
    verify(app, s)
    saved = book["rules"].get(event.uid)
    require(saved and saved["status"] == ("inactive" if manual else "test eligible"), "inactive")
    head = saved["versions"][-1]
    require(event.revision == head["revision"], "old_revision")
    now = now_for(app)
    at = instant(event)
    require(
        datetime.fromisoformat(head["created"] if manual else saved["effective"])
        <= at
        <= now
        < datetime.fromisoformat(head["expires"]),
        "outside_validity",
    )
    plan = recipe.Schedule.model_validate(head["rule"])
    require(supports(plan.steps[-1]) and not plan.pending, "unsupported_step")
    require(manual or on_slot(plan, at), "wrong_slot")
    return saved, plan


def prune(s, book, index):
    # Never evict ordinary R9 operations, unresolved work or student review items.
    if len(index["tasks"]) < queue.LIMIT:
        return
    for rid, key in book.get("runs", {}).items():
        task = queue.get(index, key)
        if task["status"] != "done" or task["resource"] != PREFIX + rid:
            continue
        row = fetch(s, rid)
        if (
            row.data.get("items")
            or row.data.get("holds")
            or row.data.get("status") not in {"done", "empty"}
        ):
            continue
        s.delete(row)
        del book["runs"][rid]
        del index["tasks"][key]
        return
    raise HTTPException(409, "job_history_full")


def admit(app, event, manual=False):
    authorize_operation(app)
    mode = "manual" if manual else "scheduled"
    at = instant(event)
    stamp = at.isoformat()
    with app.state.sessions.begin() as s:
        state(s)
        book = rules.read(s)
        saved, plan = current(app, s, book, event, manual)
        now = now_for(app)
        rid = fingerprint([book["owner"], mode, event.uid, event.revision, stamp])
        runs = book.setdefault("runs", {})
        if rid in runs:
            return dict(run=rid, job=runs[rid], replay=True)
        require(now - at <= WINDOW, "missed_slot")
        # Per-rule high water marks survive pruning and revision changes.
        last = saved.setdefault("claimed", {})
        require(mode not in last or at > datetime.fromisoformat(last[mode]), "slot_claimed")
        with queue.locked(s, app) as index:
            prior = saved.get("last")
            if prior in runs:
                prior_task = queue.get(index, runs[prior])
                require(prior_task["status"] in worker.FINAL, "overlap")
            prune(s, book, index)
            job, new = queue.reserve(
                s, index, "discovery", PREFIX + rid, event.revision, {"run": rid}
            )
            require(new and not s.get(PlanningState, slot(rid)), "identity_conflict")
            run = dict(
                id=rid,
                owner=book["owner"],
                job=job,
                mode=mode,
                uid=event.uid,
                revision=event.revision,
                version=saved["version"],
                at=stamp,
                accepted=now.isoformat(),
                status="queued",
                items={},
                holds=[],
                steps={k: "pending" for k in plan.steps},
                name=saved["versions"][-1]["name"],
            )
            s.add(PlanningState(id=slot(rid), version=1, data=run))
            runs[rid] = job
            saved["last"] = rid
            last[mode] = stamp
            rules.write(s, book)
    # A lost response does not create a second dispatch. R9 can resume by key.
    jobs.relay(app, job)
    return dict(run=rid, job=job, replay=False)


def history(app, s, book):
    runs = book.get("runs", {})
    if not runs:
        return []
    index = queue.read(s, queue.owner(app))
    ids = list(runs)[-40:]
    rows = s.scalars(select(PlanningState).where(PlanningState.id.in_([slot(i) for i in ids])))
    by_id = {r.data["id"]: r.data for r in rows}
    records = []
    for rid in reversed(ids):
        if rid not in by_id:
            continue
        record = by_id[rid]
        require(record["owner"] == book["owner"])
        if record["job"] not in index["tasks"]:
            continue
        task = queue.view(record["job"], queue.get(index, record["job"]), clock())
        shown = {
            k: v for k, v in record.items() if k not in {"owner", "selection", "items", "version"}
        }
        if task["status"] != "done":
            shown["status"] = task["status"]
        records.append(dict(**shown, outputs=list(record["items"]), task=task))
    return records


def install(router, app):
    from app.workbench import automation_results

    automation_results.install(router, app)

    @router.post("/automations/simulate")
    def simulate(body: Event):
        return admit(app, body, True)


def machine(app, grant, key, port):
    if not isinstance(key, str) or len(key) < 32 or key == grant.session or not key.isascii():
        raise ValueError("dedicated_key_required")
    host = f"127.0.0.1:{port}"
    api = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @api.middleware("http")
    async def boundary(request: Request, call_next):
        h = request.headers
        length = h.get("content-length", "")
        supplied = h.get("x-automation-key", "")
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or h.getlist("host") != [host]
            or h.getlist("origin") != ["http://" + host]
            or "cookie" in h
            or "transfer-encoding" in h
            or "authorization" in h
            or request.query_params
            or h.get("content-type") != "application/json"
            or not length.isdigit()
            or len(length) > 4
            or int(length) > 512
            or len(h.getlist("x-automation-key")) != 1
            or not supplied.isascii()
            or not compare_digest(supplied, key)
        ):
            return JSONResponse({"detail": "unauthorized"}, status_code=403)
        try:
            with member(app, grant):
                response = await call_next(request)
                response.headers["Cache-Control"] = "no-store"
                return response
        except PermissionError:
            return JSONResponse({"detail": "unauthorized"}, status_code=403)

    @api.post(PATH)
    def trigger(body: Event):
        return admit(app, body)

    return api
