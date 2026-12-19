from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.profiles.store import active
from app.repositories.planning import PlanningState, state


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Revision(Strict):
    version: int = Field(ge=1)


def history(app):
    with app.state.sessions() as s:
        row = s.get(PlanningState, "operator")
        return row.data if row else {}


@contextmanager
def edit(app, version):
    with app.state.sessions.begin() as s:
        row = state(s)
        if row.version != version:
            raise HTTPException(409, "stale_workspace")
        local = deepcopy(row.data.get("workbench", {}))
        yield local, s, row
        if local != row.data.get("workbench", {}):
            row.data = {**row.data, "workbench": local}
            row.version += 1


def confirmed(view):
    if not view or view.onboarding.origin == "demo":
        return []
    return [f for f in view.facts if active(f) and f.source != "demo"]


def clock():
    return datetime.now(UTC)
