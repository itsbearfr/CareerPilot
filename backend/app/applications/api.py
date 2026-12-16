from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import select

from app.applications.domain import ApplicationError, NewApplication, Owner, Status
from app.applications.service import Command, create_application, execute, snapshot
from app.applications.sync import synchronize
from app.matching.schemas import StrictModel
from app.models import Application, ApplicationAttempt, ApplicationHistory, QueueInbox, QueueOutbox


class CreateRequest(StrictModel):
    event_id: str = Field(pattern=r"^[a-zA-Z0-9:_-]{1,80}$")
    application: NewApplication


def router(sessions, authorize, adapter):
    routes = APIRouter(
        prefix="/sandbox", tags=["sandbox applications"], dependencies=[Depends(authorize)]
    )

    def safe(action):
        try:
            return action()
        except ApplicationError as exc:
            raise HTTPException(409, detail=str(exc)) from None
        except (ValueError, KeyError, TypeError):
            raise HTTPException(422, detail="Invalid sandbox inputs") from None

    @routes.post("/applications")
    def create(body: CreateRequest):
        def action():
            with sessions.begin() as session:
                return create_application(session, body.application, body.event_id)

        return safe(action)

    @routes.get("/applications")
    def applications(
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        status: Status | None = None,
        owner: Owner | None = None,
    ):
        statement = select(Application).order_by(Application.created_at).offset(offset).limit(limit)
        if status is not None:
            statement = statement.where(Application.status == status)
        if owner is not None:
            statement = statement.where(Application.owner == owner)
        with sessions() as session:
            return [snapshot(a) for a in session.scalars(statement)]

    @routes.get("/applications/{application_id}")
    def details(application_id: str):
        with sessions() as session:
            app = session.get(Application, application_id)
            if not app:
                raise HTTPException(404, "Application not found")
            history = session.scalars(
                select(ApplicationHistory)
                .where(ApplicationHistory.application_id == application_id)
                .order_by(ApplicationHistory.version)
            )
            return {
                **snapshot(app),
                "package": app.package,
                "attempts": [
                    {
                        "id": a.id,
                        "owner": a.owner,
                        "status": a.status,
                        "claimed_at": a.claimed_at.isoformat(),
                        "lease_until": a.lease_until.isoformat(),
                        "error_code": a.error_code,
                        "evidence": a.evidence,
                    }
                    for a in session.scalars(
                        select(ApplicationAttempt)
                        .where(ApplicationAttempt.application_id == application_id)
                        .order_by(ApplicationAttempt.claimed_at)
                    )
                ],
                "history": [
                    {
                        "event_id": h.event_id,
                        "actor": h.actor,
                        "action": h.action,
                        "from": h.from_status,
                        "to": h.to_status,
                        "at": h.occurred_at.isoformat(),
                        "version": h.version,
                    }
                    for h in history
                ],
            }

    @routes.post("/applications/{application_id}/commands")
    def command(application_id: str, body: Command):
        def action():
            with sessions.begin() as session:
                return execute(session, application_id, body)

        return safe(action)

    @routes.post("/queue/sync")
    def sync():
        return safe(lambda: synchronize(sessions, adapter))

    @routes.get("/queue/conflicts")
    def conflicts(limit: int = Query(50, ge=1, le=200)):
        with sessions() as session:
            return [
                {
                    "event_id": r.event_id,
                    "error_code": r.error_code,
                    "received_at": r.received_at.isoformat(),
                }
                for r in session.scalars(
                    select(QueueInbox)
                    .where(QueueInbox.outcome == "conflict")
                    .order_by(QueueInbox.received_at.desc())
                    .limit(limit)
                )
            ]

    @routes.get("/queue/pending")
    def pending(limit: int = Query(50, ge=1, le=200)):
        with sessions() as session:
            return [
                {
                    "event_id": r.id,
                    "application_id": r.application_id,
                    "version": r.version,
                    "attempts": r.attempts,
                    "error_code": r.error_code,
                }
                for r in session.scalars(
                    select(QueueOutbox)
                    .where(QueueOutbox.delivered.is_(False))
                    .order_by(QueueOutbox.application_id, QueueOutbox.version)
                    .limit(limit)
                )
            ]

    return routes
