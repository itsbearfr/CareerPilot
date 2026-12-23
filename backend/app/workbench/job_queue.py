"""Workspace outbox for bounded, private work. No broker is a source of truth."""

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import text

from app.dashboard.ownership import namespace, revalidate, task_scope, verify_database
from app.repositories.planning import PlanningState
from app.workbench import worker
from app.workbench.common import clock
from app.workbench.planner import fingerprint

INDEX = "job-outbox-v1"
LIMIT = 500
LEASE = 60
DELIVERY = 30


def owner(app):
    expected = namespace(app.state.principal)
    revalidate(expected)
    return task_scope()


def read(s, scope):
    row = s.get(PlanningState, INDEX, populate_existing=True)
    if row and row.data["scope"] != scope:
        raise PermissionError("workspace_changed")
    return row.data if row else dict(scope=scope, tasks={}, seen=[])


@contextmanager
def locked(s, app):
    # Separate from the operator lock. Job progress never invalidates a planning revision.
    # A transaction needing both takes the domain lock first.
    s.execute(text("SET LOCAL lock_timeout = '5s'"))
    scope = owner(app)
    verify_database(s, namespace(app.state.principal))
    s.execute(text("SELECT pg_advisory_xact_lock(710051239)"))
    data = deepcopy(read(s, scope))
    now = clock()
    for key, task in data["tasks"].items():
        if task["status"] in {"working", "dispatched"} and expired(task, now):
            settle(task, now)
            if task["status"] in worker.FINAL:
                forget(s, key)
    yield data
    if scope != owner(app):
        raise PermissionError("workspace_changed")
    row = s.get(PlanningState, INDEX)
    if row is None:
        s.add(PlanningState(id=INDEX, version=1, data=data))
    elif row.data != data:
        row.data = data
        row.version += 1


def pending(key):
    return "j9-" + key[:27]


def expired(task, now):
    return datetime.fromisoformat(task["due"]) <= now


def settle(task, now):
    if expired(task, now):
        if task["status"] == "dispatched":
            task.update(status="held", error="reconciliation")
        elif task["status"] == "working" and task["attempts"] >= 3:
            task.update(status="failed", error="timeout")


def view(key, task, now):
    from app.workbench.diagnostics import correlation

    task = task.copy()
    settle(task, now)
    active = task["status"] in {"working", "queued"}
    due = datetime.fromisoformat(task["due"])
    if task["status"] == "queued":
        due = max(due, datetime.fromisoformat(task["retry"]))
    result = {
        k: task.get(k)
        for k in (
            "queue",
            "status",
            "attempts",
            "progress",
            "error",
            "delivery",
            "created",
            "summary",
        )
    }
    return dict(
        id=key,
        correlation=correlation(key),
        **result,
        **({"automation": True} if str(task.get("resource", "")).startswith("automation:") else {}),
        cancellable=active,
        resumable=active and now >= due,
        retryAt=due.isoformat() if active else None,
    )


def get(book, key):
    task = book["tasks"].get(key)
    if not task or task["scope"] != book["scope"]:
        raise HTTPException(404, "unknown_job")
    return task


def forget(s, key):
    entry = s.get(PlanningState, pending(key))
    if entry is not None and entry.data.get("id") == key:
        s.delete(entry)


def reserve(s, book, queue, resource, revision, request):
    now = clock()
    key = fingerprint([book["scope"], queue, resource, revision])
    if key in book["tasks"]:
        return key, False
    if len(book["tasks"]) >= LIMIT:
        raise HTTPException(409, "job_history_full")
    if s.get(PlanningState, pending(key)):
        raise HTTPException(409, "job_conflict")
    # Only the approved input is staged privately. Redis never receives this row.
    s.add(PlanningState(id=pending(key), version=revision, data=dict(id=key, request=request)))
    worker.reserve(book, queue, resource, revision, now, book["scope"])
    task = get(book, key)
    task.update(
        delivery="pending", retry=now.isoformat(), publications=0, checksum=fingerprint(request)
    )
    from app.workbench import member_jobs

    if member_jobs.enabled():
        member_jobs.bind(task, key)
    return key, True


def load(s, key, task):
    entry = s.get(PlanningState, pending(key))
    if (
        not entry
        or entry.version != task["revision"]
        or entry.data.get("id") != key
        or task["checksum"] != fingerprint(entry.data.get("request"))
        or key != fingerprint([task["scope"], task["queue"], task["resource"], task["revision"]])
    ):
        raise HTTPException(409, "invalid_job")
    return entry.data["request"]


def ticket(app, key, revision):
    with app.state.sessions.begin() as s, locked(s, app) as book:
        task = get(book, key)
        now = clock()
        from app.workbench import member_jobs

        if not member_jobs.accepts(task, key):
            return None, "denied"
        if "authority" in task and task["status"] == "working" and expired(task, now):
            return None, "resume_required"
        settle(task, now)
        if task["revision"] != revision or task["queue"] == "executor":
            return None, "obsolete"
        if task["status"] in worker.FINAL or not expired(task, now):
            return None, task["status"]
        if task["queue"] not in worker.QUEUES[:3]:
            task.update(status="failed", error="invalid_queue")
            return None, "failed"
        if any(
            t["queue"] == task["queue"] and t["status"] == "working" and not expired(t, now)
            for t in book["tasks"].values()
        ):
            task.update(
                error="queue_busy",
                delivery="deferred",
                retry=(now + timedelta(seconds=2)).isoformat(),
            )
            return None, "queued"
        attempt = worker.claim(task, now)
        if not attempt:
            return None, task["status"]
        task.update(
            due=(now + timedelta(seconds=LEASE)).isoformat(),
            error=None,
            delivery="received",
            progress=20,
        )
        return (attempt, task.copy()), "working"


def complete(s, app, key, attempt, summary=None):
    # Fence at the final database write, inside the same transaction as the domain update.
    with locked(s, app) as book:
        task = get(book, key)
        now = clock()
        if expired(task, now) or not worker.finish(task, attempt, "ok", now):
            raise HTTPException(409, "claim_lost")
        if summary is not None:
            task["summary"] = summary
        forget(s, key)


def failure(app, key, attempt, code, transient):
    with app.state.sessions.begin() as s, locked(s, app) as book:
        task = get(book, key)
        now = clock()
        if task["attempts"] != attempt or task["status"] != "working":
            return task["status"]
        if expired(task, now):
            settle(task, now)
            return task["status"]
        worker.finish(task, attempt, "transient" if transient else "failed", now)
        task.update(error=code, retry=task["due"])
        if task["status"] == "failed":
            forget(s, key)
        return task["status"]


def cancel(app, key):
    with app.state.sessions.begin() as s, locked(s, app) as book:
        task = get(book, key)
        now = clock()
        settle(task, now)
        if not view(key, task, now)["cancellable"]:
            raise HTTPException(409, "job_already_closed")
        worker.cancel(task)
        forget(s, key)
        return view(key, task, now)
