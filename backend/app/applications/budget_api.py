from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app.applications.budgets import Kind, Limits, configure, isolated, reserve, settle, usage
from app.applications.domain import ApplicationError, Owner
from app.matching.schemas import StrictModel
from app.models import CampaignBudget


class ConfigureBudget(StrictModel):
    limits: Limits
    expected_version: int = Field(ge=0)


class ReserveBudget(StrictModel):
    kind: Kind
    work_key: str = Field(pattern=r"^sandbox:[a-zA-Z0-9:_-]{1,180}$")
    owner: Owner


class ResolveBudget(StrictModel):
    status: str
    evidence: str = Field(pattern=r"^sandbox://[a-zA-Z0-9/_-]{1,200}$")
    manual: bool = False


def router(sessions, authorize):
    routes = APIRouter(
        prefix="/integration-sandbox/budgets",
        tags=["proposed campaign budgets"],
        dependencies=[Depends(authorize)],
    )

    def run(action):
        try:
            with sessions.begin() as session:
                isolated(session)
                return action(session)
        except ApplicationError as exc:
            raise HTTPException(409, str(exc)) from None

    @routes.put("/{budget_id}")
    def put(budget_id: str, body: ConfigureBudget):
        def action(s):
            r = configure(s, budget_id, body.limits, body.expected_version)
            return {"id": r.id, "version": r.version, "config": r.config, "history": r.history}

        return run(action)

    @routes.get("/{budget_id}")
    def get(budget_id: str):
        def action(s):
            r = s.get(CampaignBudget, budget_id)
            if r is None:
                raise ApplicationError("budget_not_found")
            day = datetime.now(UTC).astimezone(ZoneInfo(r.config["timezone"])).date().isoformat()
            return {
                "id": r.id,
                "version": r.version,
                "config": r.config,
                "local_day": day,
                "used": {
                    k: usage(s, budget_id, k, day)
                    for k in ["eligibility", "preparation", "submission", "outreach"]
                },
            }

        return run(action)

    @routes.post("/{budget_id}/reservations")
    def post(budget_id: str, body: ReserveBudget):
        def action(s):
            r = reserve(s, budget_id, body.kind, body.work_key, body.owner)
            return {"id": r.id, "owner": r.owner, "status": r.status, "live_authorized": False}

        return run(action)

    @routes.post("/reservations/{reservation_id}/resolve")
    def resolve(reservation_id: str, body: ResolveBudget):
        def action(s):
            r = settle(s, reservation_id, body.status, body.evidence, manual=body.manual)
            return {"id": r.id, "status": r.status, "live_authorized": False}

        return run(action)

    return routes
