"""Optional broker adapter for local, data-only work. No campaign executor."""

import re
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta

from app.dashboard.ownership import task_scope
from app.repositories.planning import state
from app.workbench.common import clock
from app.workbench.planner import fingerprint

QUEUES = ("discovery", "documents", "notifications", "executor")
FINAL = {"done", "held", "cancelled", "failed"}


def reserve(local, queue, resource, revision, now, workspace="operator"):
    if queue not in QUEUES:
        raise ValueError("unsupported_queue")
    key = fingerprint([workspace, queue, resource, revision])
    table = local.setdefault("tasks", {})
    if len(table) >= 500 and key not in table:
        raise ValueError("queue_full")
    table.setdefault(
        key,
        dict(
            queue=queue,
            resource=resource,
            revision=revision,
            scope=workspace,
            status="queued",
            attempts=0,
            due=now.isoformat(),
            progress=0,
            created=now.isoformat(),
            error=None,
        ),
    )
    return key


def claim(task, now):
    status = task["status"]
    if status in FINAL or datetime.fromisoformat(task["due"]) > now:
        return None
    if task["queue"] == "executor" or status == "dispatched":
        task.update(status="held", error="review_original_ledger")
        return None
    if task["attempts"] >= 3:
        task.update(status="failed", error="exhausted")
        return None
    attempt = task["attempts"] + 1
    task.update(
        status="working",
        attempts=attempt,
        due=(now + timedelta(seconds=90)).isoformat(),
        progress=10,
    )
    return attempt


def finish(task, attempt, outcome, now):
    if task["status"] != "working" or task["attempts"] != attempt:
        return False
    if outcome == "ok":
        task.update(status="done", progress=100, error=None, finished=now.isoformat())
    elif outcome == "transient" and attempt < 3:
        delay = 2**attempt + int(fingerprint([task["resource"], attempt])[:2], 16) % 4
        task.update(
            status="queued", due=(now + timedelta(seconds=delay)).isoformat(), error="temporary"
        )
    elif outcome == "unknown":
        task.update(status="held", error="reconciliation")
    else:
        task.update(status="failed", error="failed")
    return True


def cancel(task):
    if task["status"] in {"working", "queued"}:
        task.update(status="cancelled")


@contextmanager
def locked(sessions):
    with sessions.begin() as s:
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        yield local
        if row.data.get("workbench", {}) != local:
            row.data = {**row.data, "workbench": local}
            row.version += 1


def run(sessions, key, revision):
    owner = task_scope()
    with locked(sessions) as local:
        task = local.get("tasks", {}).get(key)
        if not task or task["scope"] != owner or task["revision"] != revision:
            return "obsolete"
        attempt = claim(task, clock())
        if not attempt:
            return task["status"]
    # Re-read canonical state. No payload from the broker is executable.
    with locked(sessions) as local:
        task = local["tasks"][key]
        if task["attempts"] != attempt or task["status"] != "working":
            return "superseded"
        if task_scope() != owner or task["scope"] != owner or task["revision"] != revision:
            raise PermissionError("session_changed")
        target = {"documents": "studio", "notifications": "notices", "discovery": "vacancies"}[
            task["queue"]
        ]
        size = len(local.get(target, []))
        finish(task, attempt, "ok", clock())
        task["count"] = size
        return "done"


def broker(handler, url="memory://", eager=False, *, domain=None):
    from celery import Celery
    from kombu import Queue

    app = Celery("careerpilot_local", broker=url)
    app.conf.update(
        task_always_eager=eager,
        task_ignore_result=True,
        task_serializer="json",
        accept_content=["json"],
        task_queues=tuple(Queue(q) for q in QUEUES),
        task_create_missing_queues=False,
        worker_prefetch_multiplier=1,
        task_time_limit=60,
        task_soft_time_limit=50,
        task_publish_retry=False,
        broker_connection_timeout=2,
        broker_transport_options={
            "socket_connect_timeout": 2,
            "socket_timeout": 2,
            "max_retries": 0,
        },
        task_send_sent_event=False,
        worker_send_task_events=False,
        task_store_errors_even_if_ignored=False,
    )

    @app.task(name="local.inspect", shared=False, max_retries=0, acks_late=False)
    def inspect(key, revision):
        if (
            type(key) is not str
            or not re.fullmatch("[a-f0-9]{64}", key)
            or type(revision) is not int
        ):
            return "invalid"
        return handler(key, revision)

    if domain is not None:

        @app.task(
            name="local.work", shared=False, max_retries=0, acks_late=False, ignore_result=True
        )
        def work(key, revision):
            if (
                not isinstance(key, str)
                or not re.fullmatch("[a-f0-9]{64}", key)
                or type(revision) is not int
                or revision < 1
            ):
                return "invalid"
            return domain(key, revision)

    return app, inspect


def publish(task, key, record):
    try:
        task.apply_async(args=(key, record["revision"]), queue=record["queue"], task_id=key)
    except (ConnectionError, TimeoutError, OSError):
        return "broker_unavailable"
    return "queued"


def install(router, app):
    from fastapi import HTTPException

    from app.workbench import jobs
    from app.workbench.common import Revision, edit, history

    jobs.install(router, app)

    @router.get("/tasks")
    def tasks():
        rows = history(app).get("workbench", {}).get("tasks", {})
        return {
            "mode": "inline",
            "broker": "disabled",
            "tasks": [
                {k: r.get(k) for k in ("status", "queue", "progress", "error", "count")}
                for r in list(rows.values())[-20:]
            ],
        }

    @router.post("/tasks/{queue}")
    def inspect_local(queue: str, body: Revision):
        if queue not in QUEUES[:3]:
            raise HTTPException(422, "unsupported_queue")
        with edit(app, body.version) as (local, s, row):
            key = reserve(local, queue, "inventory", row.version, clock(), task_scope())
        return {"status": run(app.state.sessions, key, body.version)}
