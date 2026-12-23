"""Post-commit relay and bounded polling for opt-in local workspace jobs."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import timedelta
from threading import BoundedSemaphore

from fastapi import HTTPException, Query

from app.workbench import discovery, exports, handoff, job_work, worker
from app.workbench import job_queue as queue
from app.workbench.common import clock, history

_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="local-job")
_SLOTS = BoundedSemaphore(6)


def mode():
    value = os.getenv("CAREERPILOT_LOCAL_JOBS", "disabled")
    if value == "process":
        from app.workbench.member_jobs import enabled

        return value if enabled() else "disabled"
    return value if value in {"inline", "local", "broker"} else "disabled"


def consume(app, key, revision, *, standalone=False):
    if (
        not isinstance(key, str)
        or not re.fullmatch("[a-f0-9]{64}", key)
        or type(revision) is not int
        or revision < 1
    ):
        return "invalid"
    try:
        if standalone and mode() == "process":
            from app.dashboard.ownership import _current
            from app.workbench.member_jobs import JobGrant

            if not isinstance(_current.get(), JobGrant):
                return "denied"
        elif standalone and (
            mode() != "broker" or status(app, key)["queue"] not in {"discovery", "notifications"}
        ):
            return "obsolete"
        return job_work.run(app, key, revision)
    except (PermissionError, HTTPException):
        return "obsolete"
    except Exception:
        # Connection loss after a commit can be ambiguous. A new request must reload the row.
        return "unavailable"


def background(app, key, revision):
    if not _SLOTS.acquire(blocking=False):
        return False
    ctx = copy_context()
    try:
        future = _POOL.submit(ctx.run, consume, app, key, revision)
    except RuntimeError:
        _SLOTS.release()
        return False
    future.add_done_callback(lambda _: _SLOTS.release())
    return True


def status(app, key):
    with app.state.sessions() as s:
        book = queue.read(s, queue.owner(app))
        return queue.view(key, queue.get(book, key), clock())


def relay(app, key, *, local=False):
    job_work.ready()
    with app.state.sessions.begin() as s, queue.locked(s, app) as book:
        task = queue.get(book, key)
        now = clock()
        queue.settle(task, now)
        if not queue.view(key, task, now)["resumable"]:
            return queue.view(key, task, now)
        if task["queue"] not in worker.QUEUES[:3] or task["publications"] >= 6:
            task.update(status="failed", error="delivery_exhausted")
            queue.forget(s, key)
            return queue.view(key, task, now)
        if local and mode() == "broker":
            book["broker"] = "degraded"
        revision = task["revision"]
        task.update(
            publications=task["publications"] + 1,
            delivery="publishing",
            retry=(now + timedelta(seconds=queue.DELIVERY)).isoformat(),
        )
        number = task["publications"]
        if task["status"] == "working":
            task["status"] = "queued"
        kind = task["queue"]

    transport = mode()
    if transport in {"disabled", "process"}:
        return status(app, key)
    if local:
        transport = "inline"
    if transport == "broker":
        # Member grants and private document roots must stay with their own host.
        publisher = getattr(app.state, "job_publisher", None)
        scoped = queue.owner(app) != "operator" or kind == "documents"
        if scoped:
            transport = "local"
        else:
            try:
                outcome = (
                    worker.publish(publisher, key, task) if publisher else "broker_unavailable"
                )
            except Exception:
                outcome = "broker_unavailable"
            with app.state.sessions.begin() as s, queue.locked(s, app) as book:
                current = queue.get(book, key)
                if current["publications"] == number:
                    book["broker"] = "degraded" if outcome != "queued" else "published"
                    if current["status"] == "queued" and current["delivery"] == "publishing":
                        current["delivery"] = "broker" if outcome == "queued" else "fallback"
            if outcome == "queued":
                return status(app, key)
            # Lost publish acknowledgement may still deliver. The same fenced key is safe.
            transport = "inline"
    if transport == "inline":
        consume(app, key, revision)
    elif not background(app, key, revision):
        with app.state.sessions.begin() as s, queue.locked(s, app) as book:
            current = queue.get(book, key)
            if current["status"] == "queued" and current["publications"] == number:
                current.update(
                    error="queue_busy",
                    delivery="deferred",
                    retry=(clock() + timedelta(seconds=2)).isoformat(),
                )
    return status(app, key)


def start(app, kind, body):
    key, created = job_work.stage(app, kind, body)
    return relay(app, key) if created else status(app, key)


def listing(app, before=None):
    if mode() == "disabled":
        return dict(mode="disabled", broker="disabled", jobs=[])
    scope = queue.owner(app)
    local = history(app).get("workbench", {})
    with app.state.sessions() as s:
        book = queue.read(s, scope)
    items = job_work.events(local)
    keys = list(reversed(book["tasks"]))
    if before is not None:
        queue.get(book, before)
        keys = keys[keys.index(before) + 1 :]
    now = clock()
    broker = book.get("broker", "unverified") if mode() == "broker" else "disabled"
    return dict(
        mode=mode(),
        broker=broker,
        snapshot=job_work.snapshot(scope, items),
        unread=len(items.keys() - set(book["seen"])),
        jobs=[queue.view(k, queue.get(book, k), now) for k in keys[:20]],
        before=keys[19] if len(keys) > 20 else None,
    )


def install(router, app):
    if mode() == "broker" and os.getenv("CAREERPILOT_JOB_PUBLISHER") == "1":
        from app.dashboard.ownership import OPERATOR

        if app.state.principal == OPERATOR:
            try:
                from app.workbench.local_worker import binding

                app.state.job_publisher = binding(app.state.sessions).tasks["local.work"]
            except ImportError:
                app.state.job_publisher = None

    @router.get("/jobs")
    def list_jobs(before: str | None = Query(None, pattern="^[a-f0-9]{64}$")):
        return listing(app, before)

    @router.post("/jobs/discovery")
    def capture(body: discovery.Review):
        return start(app, "discovery", body)

    @router.post("/jobs/notifications")
    def digest(body: job_work.Snapshot):
        return start(app, "notifications", body)

    @router.post("/jobs/documents")
    def export(body: exports.Publish):
        return start(app, "documents", body)

    @router.post("/jobs/executor")
    def executor(body: handoff.Decision):
        return job_work.simulate(app, body)

    @router.get("/jobs/{key}")
    def inspect(key: str):
        from fastapi.responses import JSONResponse

        from app.workbench.diagnostics import event

        job_work.ready()
        result = status(app, key)
        return JSONResponse(
            result, headers={"X-Job-Correlation": event("request", key, result["status"])}
        )

    @router.post("/jobs/{key}/resume")
    def resume(key: str):
        return relay(app, key)

    @router.post("/jobs/{key}/local")
    def finish_locally(key: str):
        return relay(app, key, local=True)

    @router.post("/jobs/{key}/cancel")
    def cancel(key: str):
        job_work.ready()
        return queue.cancel(app, key)
