"""CareerPilot prospective production budget, canonical reservation tables; no browser effects."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.applications.budgets import usage
from app.applications.domain import ApplicationError

BUDGET = "careerpilot-prospective-applications"


def check_database(session):
    url = session.get_bind().url
    if url.database != "careerpilot_applications" or url.host not in {"localhost", "127.0.0.1"}:
        raise ApplicationError("production_application_database_required")
    if session.scalar(text("select current_database()")) != url.database:
        raise ApplicationError("production_application_database_required")


def capacity(session, now=None):
    check_database(session)
    now = now or datetime.now(UTC)
    day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    used = usage(session, BUDGET, "submission", day)
    return {
        "scope": "careerpilot_prospective_only",
        "day": day,
        "limit": 30,
        "reserved_or_consumed": used,
        "remaining": max(0, 30 - used),
        "global_remaining": None,
        "legacy_resolved": False,
    }


def reserve(session, work_key, *, approved_package_hash, now=None):
    check_database(session)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('careerpilot-production-budget',0))")
    )
    control = session.execute(
        text("SELECT stopped FROM application_execution.control FOR UPDATE")
    ).scalar_one()
    if control:
        raise ApplicationError("production_application_stop_active")
    # Approval/dispatch bridge deliberately unavailable until employer contract and final GO.
    raise ApplicationError("exact_real_application_authorization_required")
