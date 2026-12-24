"""Compile a single inactive manual n8n fixture. Never create grants or import workflows."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path


def compile_manual(saved, at, now):
    """Input is the inactive response to a synthetic save, before test qualification."""
    from app.workbench import occurrences as occ
    from app.workbench.recipe import Schedule

    if any(t.utcoffset() != timedelta(0) or t.microsecond for t in (at, now)):
        raise ValueError("use UTC seconds")
    head = saved["versions"][-1]
    plan = Schedule.model_validate(head["rule"])
    if not (
        saved["status"] == "inactive"
        and head["revision"] == len(saved["versions"])
        and datetime.fromisoformat(head["created"])
        <= at
        <= now
        < datetime.fromisoformat(head["expires"])
        and now - at <= occ.WINDOW
        and occ.supports(plan.steps[-1])
        and occ.on_slot(plan, at)
    ):
        raise ValueError("ineligible snapshot or slot")
    event = occ.Event(
        uid=saved["uid"], revision=head["revision"], at=at.astimezone(UTC).isoformat()
    )

    # Use only the reviewed contract. Never copy credentials, expressions or extra nodes.
    path = Path(__file__).resolve().parents[1] / "workflows/n8n/automation.json"
    existing = json.loads(path.read_text("utf8"))
    node = existing["nodes"][1]
    options = dict(timeout=10000, redirect=dict(redirect=dict(followRedirects=False)))
    if (
        existing["active"] is not False
        or node["type"] != "n8n-nodes-base.httpRequest"
        or node["typeVersion"] != 4.2
        or node["retryOnFail"] is not False
        or node["parameters"]["options"] != options
        or node["parameters"]["genericAuthType"] != "httpHeaderAuth"
    ):
        raise ValueError("review workflow contract")
    origin = "http://127.0.0.1:8039"
    params = dict(
        method="POST",
        url=origin + occ.PATH,
        authentication="genericCredentialType",
        genericAuthType="httpHeaderAuth",
        sendHeaders=True,
        headerParameters=dict(parameters=[dict(name="Origin", value=origin)]),
        sendBody=True,
        specifyBody="json",
        jsonBody=event.model_dump_json(),
        options=options,
    )
    return dict(
        name="CareerPilot isolated manual rehearsal",
        active=False,
        nodes=[
            dict(
                id="manual",
                name="Manual",
                type="n8n-nodes-base.manualTrigger",
                typeVersion=1,
                parameters={},
                position=[0, 0],
            ),
            dict(
                id="occurrence",
                name="Occurrence",
                type=node["type"],
                typeVersion=node["typeVersion"],
                parameters=params,
                position=[320, 0],
                retryOnFail=False,
            ),
        ],
        connections=dict(Manual=dict(main=[[dict(node="Occurrence", type="main", index=0)]])),
        settings=dict(
            executionOrder="v1",
            saveManualExecutions=False,
            saveDataErrorExecution="none",
            saveDataSuccessExecution="none",
            saveExecutionProgress=False,
        ),
    )
