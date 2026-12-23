"""Bounded domain operations. Only safe work can be claimed by message delivery."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.repositories.planning import state
from app.workbench import discovery, exports, handoff, review, simulation, worker
from app.workbench import job_queue as queue
from app.workbench.common import Strict, clock
from app.workbench.planner import fingerprint


class Snapshot(Strict):
    snapshot: str = Field(pattern="^[a-f0-9]{64}$")


def events(local):
    # No company, URL or private listing details in the inbox or transport.
    result = {}
    for kind, field in (("capture", "notices"), ("board", "boardAlerts")):
        for n in local.get(field, [])[-200:]:
            label = n.get("kind", "new")
            if label in {"new", "changed", "reopened", "closed"}:
                result[fingerprint([kind, n])] = label
    return result


def snapshot(scope, items):
    return fingerprint([scope, "digest-v1", items])


def ready():
    from app.workbench.jobs import mode

    if mode() == "disabled":
        raise HTTPException(404, "jobs_disabled")


def stage(app, kind, body):
    ready()
    with app.state.sessions.begin() as s:
        row = state(s)
        local = row.data.get("workbench", {})
        scope = queue.owner(app)
        request = body.model_dump()
        if kind == "discovery":
            ref = discovery.confirmed_capture(body)
            revision = body.version
        elif kind == "documents":
            exports.library.enabled()
            version = exports.tailoring.saved(local, body.version)
            if version["page"]["binding"] != body.binding:
                raise HTTPException(409, "stale_version")
            ref = fingerprint([body.version, body.binding, exports.formats.VERSION])
            revision = version["number"]
        elif kind == "notifications":
            ref = body.snapshot
            revision = 1
        else:
            raise HTTPException(422, "unsupported_queue")
        with queue.locked(s, app) as book:
            key, created = queue.reserve(s, book, kind, ref, revision, request)
            if created:
                if kind == "discovery" and revision != row.version:
                    raise HTTPException(409, "stale_workspace")
                if kind == "notifications":
                    items = events(local)
                    if ref != snapshot(scope, items) or not items.keys() - set(book["seen"]):
                        raise HTTPException(409, "refresh_notices")
            return key, created


def execute(app, key, attempt, task):
    with app.state.sessions() as s:
        if "authority" in task:
            from app.workbench import member_jobs

            if not member_jobs.accepts(task, key) or task["scope"] != queue.owner(app):
                raise PermissionError("revoked")
        request = queue.load(s, key, task)
    if task["queue"] == "discovery" and task["resource"].startswith("automation:"):
        from app.workbench import automation_work

        automation_work.execute(app, key, attempt, request["run"])
        return
    if task["queue"] == "documents":

        def fence(s):
            ready()
            queue.complete(s, app, key, attempt)

        exports.publish(app, exports.Publish(**request), on_commit=fence)
        return
    with app.state.sessions.begin() as s:
        s.execute(text("SET LOCAL statement_timeout = '10s'"))
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        if task["queue"] == "discovery":
            body = discovery.Review(**request)
            if row.version != body.version or discovery.confirmed_capture(body) != task["resource"]:
                raise HTTPException(409, "stale_workspace")
            discovery.ingest(local, body.batch, clock())
            row.data = {**row.data, "workbench": local}
            row.version += 1
            ready()
            queue.complete(s, app, key, attempt, {"reviewed": len(body.batch.jobs)})
        else:
            items = events(local)
            with queue.locked(s, app) as book:
                ready()
                if snapshot(book["scope"], items) != task["resource"]:
                    raise HTTPException(409, "stale_notices")
                current = queue.get(book, key)
                now = clock()
                if queue.expired(current, now) or not worker.finish(current, attempt, "ok", now):
                    raise HTTPException(409, "claim_lost")
                new = items.keys() - set(book["seen"])
                current["summary"] = dict(Counter(items[k] for k in new))
                book["seen"] = list(items)
                queue.forget(s, key)


def run(app, key, revision):
    ready()
    ticket, status = queue.ticket(app, key, revision)
    if not ticket:
        return status
    attempt, task = ticket
    try:
        execute(app, key, attempt, task)
        return "done"
    except (TimeoutError, ConnectionError, OperationalError):
        return queue.failure(app, key, attempt, "temporary", True)
    except HTTPException as exc:
        code = "review_required" if exc.status_code in (404, 409, 422) else "unavailable"
    except Exception:
        # Poison inputs and unexpected exceptions never echo a raw error or retry.
        code = "invalid_work"
    return queue.failure(app, key, attempt, code, False)


def simulate(app, req):
    # Explicit, synchronous step only. A broker, retry, or expired lease cannot enter this path.
    ready()
    if not review.enabled() or req.action != "simulate":
        raise HTTPException(403, "explicit_simulation_required")
    with app.state.sessions.begin() as s:
        demo = simulation.runtime(app, s)
        if not demo:
            raise HTTPException(403, "simulation_unavailable")
        row = state(s)
        item = review.reviews(row.data.get("workbench", {})).get(req.key)
        if (
            not item
            or not item.get("approval")
            or not item.get("operationId")
            or item["binding"] != req.binding
            or item["revision"] != req.revision
            or item["owner"] != demo.owner
            or not item["simulation"]
        ):
            raise HTTPException(409, "approval_required")
        with queue.locked(s, app) as book:
            key, created = queue.reserve(s, book, "executor", item["operationId"], req.revision, {})
            task = queue.get(book, key)
            if not created:
                return queue.view(key, task, clock())
            if row.version != req.version or item["status"] != "review":
                raise HTTPException(409, "reload_review")
            task.update(
                status="dispatched",
                attempts=1,
                progress=20,
                delivery="explicit",
                due=(clock() + timedelta(seconds=queue.LEASE)).isoformat(),
            )
    # Only R7 can reserve capacity, verify the exact approval and call the recording transport.
    try:
        ready()
        result = handoff.act(app, req)
        accepted = result["status"] == "accepted"
    except Exception:
        accepted = False
    with app.state.sessions.begin() as s, queue.locked(s, app) as book:
        task = queue.get(book, key)
        if accepted:
            task.update(status="done", progress=100)
        else:
            task.update(status="held", error="reconciliation")
        queue.forget(s, key)
        return queue.view(key, task, clock())
