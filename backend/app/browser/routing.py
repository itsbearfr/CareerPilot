"""Portal routing is independent of eligibility scores and action authorization."""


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


def for_job(job):
    # Published structural evidence only; this projection cannot authorize execution.
    import json
    from pathlib import Path

    rows = json.loads(
        (Path(__file__).parents[1] / "dashboard/static/portal-routes.json").read_text("utf-8")
    )
    return next((r for r in rows if r["url"] == job.get("application_url")), route())
