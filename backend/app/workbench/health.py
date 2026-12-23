"""Counts and finite categorical values only. No external collector is enabled."""

import json
import logging
import time
from datetime import datetime
from uuid import uuid4

from app.workbench.common import clock, history


def health(data, now):
    local = data.get("workbench", {})
    tasks = list(local.get("tasks", {}).values())
    ages = [
        (now - datetime.fromisoformat(t["created"])).total_seconds()
        for t in tasks
        if t["status"] in {"queued", "working"}
    ]
    return dict(
        queued=len(ages),
        oldest_seconds=int(max(ages, default=0)),
        held=sum(t["status"] == "held" for t in tasks),
        failed=sum(t["status"] == "failed" for t in tasks),
        sources=len(local.get("sources", {})),
        degraded=sum(s.get("status") != "captured" for s in local.get("sources", {}).values()),
        broker="disabled",
        provider="disabled",
        scheduled=False,
    )


def install(router, app):
    @router.get("/health")
    def readiness():
        start = time.monotonic()
        from fastapi import HTTPException

        from app.dashboard.ownership import revalidate
        from app.workbench.diagnostics import dependencies

        owner = revalidate()
        required = dependencies(app)
        if not required["ready"]:
            raise HTTPException(503, required)
        data = history(app)
        metrics = health(data, clock())
        metrics.update(required)
        sources = data.get("workbench", {}).get("sources", {}).values()
        overdue = sum(
            not t.get("nextCheck") or datetime.fromisoformat(t["nextCheck"]) <= clock()
            for t in sources
        )
        metrics.update(
            overdue=overdue,
            monitoring="local_counts_only",
            fallback="local_only",
            tracing="disabled",
            freshness="no_sources"
            if not metrics["sources"]
            else "degraded"
            if metrics["degraded"]
            else "overdue"
            if overdue
            else "current",
        )
        from app.workbench import job_queue as queue
        from app.workbench import jobs

        if jobs.mode() != "disabled":
            with app.state.sessions() as s:
                book = queue.read(s, queue.owner(app))
            now = clock()
            records = [queue.view(k, t, now) for k, t in book["tasks"].items()]
            metrics["broker"] = (
                book.get("broker", "unverified") if jobs.mode() == "broker" else "disabled"
            )
            for label in ("failed", "held"):
                metrics[label] += sum(t["status"] == label for t in records)
            for record in records:
                if record["status"] in {"queued", "working", "dispatched"}:
                    metrics["queued"] += 1
                    age = int((now - datetime.fromisoformat(record["created"])).total_seconds())
                    metrics["oldest_seconds"] = max(metrics["oldest_seconds"], age)
        revalidate(owner)
        metrics["transport"] = jobs.mode()
        record = dict(
            operation="workspace_health",
            correlation=uuid4().hex,
            ms=round((time.monotonic() - start) * 1000),
            **metrics,
        )
        logging.getLogger("workbench").info(json.dumps(record))
        return record
