"""Internal planning accounting in the existing campaign ledger, never execution authority."""

from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.applications import budgets, production
from app.applications.domain import ApplicationError, Owner
from app.models import BudgetReservation, CampaignBudget


def ledger(session):
    if session.get_bind().url.database == "careerpilot_applications":
        production.check_database(session)
        session.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtextextended('careerpilot-production-budget',0))"
            )
        )
        if not session.get(CampaignBudget, production.BUDGET):
            raise ApplicationError("prospective_budget_missing")
        return production.BUDGET
    key = "sandbox-product-preparation"
    if not session.get(CampaignBudget, key):
        budgets.configure(session, key, budgets.Limits())
    budgets.lock(session, key)
    return key


def completed(session, kind, work_key, evidence):
    """Bound only safe internal evaluation/preparation; no submission/outreach support."""
    if kind not in {"eligibility", "preparation"}:
        raise ApplicationError("planning_only")
    key = ledger(session)
    if key != production.BUDGET:
        row = budgets.reserve(session, key, kind, work_key, Owner.CAREERPILOT)
        budgets.settle(session, row.id, "confirmed", "sandbox://local-planning/" + evidence)
        return row
    old = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.budget_id == key,
            BudgetReservation.kind == kind,
            BudgetReservation.work_key == work_key,
        )
    )
    if old:
        return old
    now = datetime.now(UTC)
    day = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
    policy = session.get(CampaignBudget, key)
    limit = min(
        policy.config.get(kind, {"eligibility": 200, "preparation": 50}[kind]),
        {"eligibility": 200, "preparation": 50}[kind],
    )
    if budgets.usage(session, key, kind, day) >= limit:
        raise ApplicationError("campaign_budget_exhausted")
    row = BudgetReservation(
        id=str(uuid4()),
        budget_id=key,
        kind=kind,
        work_key=work_key,
        owner="careerpilot",
        local_day=day,
        resolved_day=day,
        status="confirmed",
        created_at=now,
        history=[
            {
                "status": "confirmed",
                "at": now.isoformat(),
                "source": "internal_planning",
                "evidence_sha256": evidence,
                "external_action": False,
            }
        ],
    )
    session.add(row)
    session.flush()
    return row
