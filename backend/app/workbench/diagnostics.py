"""Local bounded diagnostics. Never include a URL, exception, task body or identity."""

import hashlib
import json
import logging
import re

from sqlalchemy import text


def correlation(key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        return "invalid"
    return hashlib.sha256(("job:" + key).encode()).hexdigest()[:20]


def event(channel, key, state):
    value = dict(
        component=channel if channel in ("request", "consumer") else "unknown",
        correlation=correlation(key),
        status=state
        if state
        in ("queued", "working", "done", "held", "failed", "cancelled", "denied", "resume_required")
        else "other",
    )
    logging.getLogger("workbench").info(json.dumps(value))
    return value["correlation"]


def dependencies(app):
    db, migration = "failed", "unknown"
    try:
        with app.state.sessions() as s:
            present = s.scalar(text("select to_regclass('public.alembic_version')"))
            db = "ready"
            migration = "missing"
            if present:
                versions = list(
                    s.scalars(text("select version_num from public.alembic_version limit 2"))
                )
                migration = "ready" if versions == ["0005"] else "incompatible"
    except Exception:
        migration = "unknown"
    return dict(database=db, migration=migration, ready=db == migration == "ready")


def trace(records, now):
    """Project only finite counters and correlation handles from the scoped outbox."""
    from datetime import UTC, datetime

    from app.workbench.insights import instant
    from app.workbench.worker import QUEUES

    result = []
    recent = sorted(
        records, key=lambda r: instant(r.get("created")) or datetime.min.replace(tzinfo=UTC)
    )
    for row in reversed(recent[-20:]):
        at = instant(row.get("created"))
        tag = row.get("correlation")
        attempts = row.get("attempts")
        state = row.get("status")
        result.append(
            dict(
                queue=row["queue"] if row.get("queue") in QUEUES else "other",
                status=state
                if state
                in ("queued", "working", "dispatched", "done", "held", "failed", "cancelled")
                else "other",
                ageSeconds=max(0, int((now - at).total_seconds())) if at else None,
                attempts=attempts if type(attempts) is int and 0 <= attempts <= 10000 else None,
                correlation=tag
                if isinstance(tag, str) and re.fullmatch("[a-f0-9]{20}", tag)
                else "invalid",
            )
        )
    return dict(
        recent=result,
        failedExports=sum(
            r.get("queue") == "documents" and r["status"] == "failed" for r in records
        ),
        stalled=sum(r["status"] == "working" and bool(r.get("resumable")) for r in records),
    )


def alerts(metrics):
    codes = [
        key for key in ("held", "failed", "stalled", "overdue", "degraded") if metrics.get(key)
    ]
    if metrics["broker"] == "degraded":
        codes.append("broker")
    if metrics["monitoring"] in ("stale", "partial"):
        codes.append("monitoring")
    if codes:
        logging.getLogger("workbench").warning(
            json.dumps(dict(operation="workspace_alert", alerts=codes))
        )
    return codes
