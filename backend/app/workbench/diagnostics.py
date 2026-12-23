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
