"""Restrict Aurora manual reports to supported post-submission observations."""

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from app.applications import assisted
from app.applications.domain import TRANSITIONS, ApplicationError, Status, digest
from app.models import Application, ApplicationHistory


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=36)
    version: int = Field(ge=1)
    target: Literal["assessment", "interview", "offer", "rejected"]
    note: str = Field(min_length=1, max_length=4000)
    confirm: StrictBool


def destinations(a):
    if not a.submitted_at or a.status not in ("submitted", "assessment", "interview"):
        return []
    return sorted(TRANSITIONS[Status(a.status)] & {"assessment", "interview", "offer", "rejected"})


def move(s, body):
    if not body.confirm or not body.note.strip():
        raise HTTPException(422, "manual_confirmation_required")
    a = s.get(Application, body.id)
    if (
        not a
        or a.mode != "assisted"
        or (a.package or {}).get("kind") != "real_opportunity_local_preparation"
        or a.version != body.version
        or body.target not in destinations(a)
    ):
        raise HTTPException(409, "review_current_stage")
    try:
        result = assisted.record(
            s, a.id, a.version, "aurora:" + digest(body.model_dump()), body.target, "", body.note
        )
    except ApplicationError:
        raise HTTPException(409, "review_current_stage") from None
    return {"version": result["version"], "status": result["status"], "external_action": False}


def enrich(s, agenda, applications):
    if not applications:
        return
    event = ApplicationHistory
    events = s.execute(
        select(
            event.application_id, event.action, event.to_status, event.occurred_at, event.version
        )
        .where(event.application_id.in_([a.id for a in applications]))
        .order_by(event.version)
    ).all()
    by_id = {}
    for e in events:
        by_id.setdefault(e.application_id, []).append(
            dict(action=e.action, to=e.to_status, at=e.occurred_at.isoformat())
        )
    for row, a in zip(agenda["applications"], applications, strict=True):
        row.update(
            version=a.version,
            created=a.created_at.isoformat(),
            owner=a.owner,
            submittedAt=a.submitted_at.isoformat() if a.submitted_at else None,
            resume=a.resume_version,
            targets=destinations(a) if a.kind == "real_opportunity_local_preparation" else [],
            history=by_id.get(a.id, []),
        )
