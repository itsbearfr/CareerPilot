"""Portal routing is independent of eligibility scores and action authorization."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path

_snapshot: ContextVar[dict | None] = ContextVar("portal_routes", default=None)


def route(
    *,
    uncertain=False,
    restricted=False,
    unsupported=False,
    manual_gates=(),
    supported=False,
    verified=False,
    evidence_current=False,
):
    if uncertain:
        state, reason = (
            "hold_uncertain",
            "Retain reservation; reconcile evidence manually; no retry.",
        )
    elif restricted or unsupported:
        state, reason = (
            "manual_or_supported_route",
            "Record limitation; move automated search to another opportunity.",
        )
    elif manual_gates:
        state, reason = (
            "manual_assistance",
            "Candidate intervention required: " + ", ".join(sorted(set(manual_gates))),
        )
    elif supported and verified and evidence_current:
        state, reason = (
            "automated_preparation",
            "Prepare exact package; STOP and separate action approval still apply.",
        )
    else:
        state, reason = (
            "verification_required",
            "Portal brand or static controls do not prove execution compatibility.",
        )
    return {
        "route": state,
        "reason": reason,
        "automatic_retry": False,
        "retain_reservation": uncertain,
        "submission_authorized": False,
    }


def _routes():
    path = Path(__file__).parents[1] / "dashboard/static/portal-routes.json"
    index = {}
    for row in json.loads(path.read_text("utf-8")):
        index.setdefault(row["url"], row)  # Preserve the first published match.
    return index


@contextmanager
def route_snapshot():
    """One structural evidence file per synchronous projection, including nested calls."""
    token = _snapshot.set(_routes())
    try:
        yield
    finally:
        _snapshot.reset(token)


def for_job(job):
    # Standalone reads always load fresh evidence. Never share nested conflicts across jobs.
    routes = _snapshot.get()
    row = (routes if routes is not None else _routes()).get(job.get("application_url"))
    return deepcopy(row) if row is not None else route()
