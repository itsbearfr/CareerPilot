"""Transactional aggregate limits. Configuration never grants action permission."""

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from sqlalchemy import or_, select, text

from app.applications.domain import ApplicationError, Owner
from app.matching.schemas import StrictModel
from app.models import BudgetBinding, BudgetReservation, CampaignBudget

Kind = Literal["eligibility", "preparation", "submission", "outreach"]


class Limits(StrictModel):
    discovery: None = None
    eligibility: int = Field(default=200, ge=0, le=100000, strict=True)
    preparation: int = Field(default=50, ge=0, le=100000, strict=True)
    submission: int = Field(default=30, ge=0, le=100000, strict=True)
    outreach: int = Field(default=10, ge=0, le=100000, strict=True)
    timezone: str = "Asia/Kolkata"
    outreach_weekdays_only: Literal[True] = True
    mode: Literal["proposed_sandbox"] = "proposed_sandbox"
    live_authorized: Literal[False] = False

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, value):
        try:
            ZoneInfo(value)
        except (KeyError, ValueError):
            raise ValueError("valid_timezone_required") from None
        return value


def isolated(session):
    url = session.get_bind().url
    if (
        url.database
        not in {"careerpilot_test", "careerpilot_integration_sandbox", "careerpilot_mvp_test"}
        or url.host not in {"localhost", "127.0.0.1"}
        or url.get_backend_name() != "postgresql"
    ):
        raise ApplicationError("isolated_budget_database_required")


def lock(session, budget_id):
    isolated(session)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "budget:" + budget_id},
    )


def configure(session, budget_id, limits: Limits, expected_version=0, now=None):
    if not budget_id.startswith("sandbox-") or len(budget_id) > 100:
        raise ApplicationError("sandbox_budget_id_required")
    lock(session, budget_id)
    now = now or datetime.now(UTC)
    row = session.get(CampaignBudget, budget_id)
    if (row.version if row else 0) != expected_version:
        raise ApplicationError("budget_version_conflict")
    if row and row.config["timezone"] != limits.timezone:
        raise ApplicationError("budget_timezone_immutable")
    config = limits.model_dump(mode="json")
    event = {"version": expected_version + 1, "at": now.isoformat(), "config": config}
    if row:
        row.config, row.version, row.history = config, expected_version + 1, [*row.history, event]
    else:
        row = CampaignBudget(id=budget_id, version=1, config=config, history=[event])
        session.add(row)
    session.flush()
    return row


def bind(session, campaign_ref, budget_id):
    lock(session, budget_id)
    if not session.get(CampaignBudget, budget_id):
        raise ApplicationError("budget_not_found")
    old = session.get(BudgetBinding, campaign_ref)
    if old and old.budget_id != budget_id:
        raise ApplicationError("budget_binding_immutable")
    if old is None:
        session.add(BudgetBinding(campaign_ref=campaign_ref, budget_id=budget_id))
        session.flush()


def usage(session, budget_id, kind, day):
    # Outstanding attempts carry across midnight; late confirmations count on both
    # their reservation and reconciliation dates. Conservative under ambiguity.
    return len(
        session.scalars(
            select(BudgetReservation).where(
                BudgetReservation.budget_id == budget_id,
                BudgetReservation.kind == kind,
                BudgetReservation.status != "released",
                or_(
                    BudgetReservation.local_day == day,
                    BudgetReservation.resolved_day == day,
                    BudgetReservation.status.in_(["pending", "uncertain"]),
                ),
            )
        ).all()
    )


def reserve(session, budget_id, kind: Kind, work_key, owner: Owner, now=None):
    if kind not in {"eligibility", "preparation", "submission", "outreach"}:
        raise ApplicationError("unknown_budget_kind")
    if owner not in set(Owner) or not work_key or len(work_key) > 200:
        raise ApplicationError("invalid_reservation_identity")
    lock(session, budget_id)
    policy = session.get(CampaignBudget, budget_id)
    if policy is None:
        raise ApplicationError("budget_not_found")
    old = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.budget_id == budget_id,
            BudgetReservation.kind == kind,
            BudgetReservation.work_key == work_key,
        )
    )
    if old:
        if old.owner != owner:
            raise ApplicationError("budget_duplicate_owner")
        return old  # Same operation's replay never spends or releases capacity.
    now = now or datetime.now(UTC)
    local = now.astimezone(ZoneInfo(policy.config["timezone"]))
    if kind == "outreach" and local.weekday() >= 5:
        raise ApplicationError("outreach_weekday_required")
    day = local.date().isoformat()
    if usage(session, budget_id, kind, day) >= policy.config[kind]:
        raise ApplicationError("campaign_budget_exhausted")
    row = BudgetReservation(
        id=str(uuid4()),
        budget_id=budget_id,
        kind=kind,
        work_key=work_key,
        owner=owner,
        local_day=day,
        status="pending",
        created_at=now,
        history=[{"status": "pending", "at": now.isoformat(), "owner": owner}],
    )
    session.add(row)
    session.flush()
    return row


def settle(session, reservation_id, status, evidence, *, manual=False, now=None):
    isolated(session)
    row = session.get(BudgetReservation, reservation_id)
    if row is None:
        raise ApplicationError("reservation_not_found")
    lock(session, row.budget_id)
    session.refresh(row)
    if status not in {"confirmed", "uncertain", "failed", "released"}:
        raise ApplicationError("invalid_budget_result")
    if row.status == status:
        return row
    if row.status not in {"pending", "uncertain"}:
        raise ApplicationError("budget_result_conflict")
    if status != "uncertain" and (not evidence or not evidence.startswith("sandbox://")):
        raise ApplicationError("sandbox_budget_evidence_required")
    if (row.status == "uncertain" and status != "uncertain" or status == "released") and not manual:
        raise ApplicationError("manual_budget_reconciliation_required")
    now = now or datetime.now(UTC)
    policy = session.get(CampaignBudget, row.budget_id)
    row.status = status
    row.resolved_day = now.astimezone(ZoneInfo(policy.config["timezone"])).date().isoformat()
    row.history = [
        *row.history,
        {"status": status, "evidence": evidence, "manual": manual, "at": now.isoformat()},
    ]
    session.flush()
    return row


def bound_budget(session, campaign_ref):
    # No opt-in changes to historical Phase 3/4 fixtures or databases.
    row = session.get(BudgetBinding, campaign_ref)
    return row.budget_id if row else None
