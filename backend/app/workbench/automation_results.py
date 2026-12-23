"""Isolated review-only R7 and R8 results. No approval, attachment or send operations."""

from copy import deepcopy

from fastapi import HTTPException
from pydantic import Field

from app.dashboard.aurora_data import catalogue
from app.repositories.planning import state
from app.workbench import dialogue, occurrences, projection, review, tailoring
from app.workbench.automations import now_for, require
from app.workbench.common import Strict, confirmed
from app.workbench.planner import fingerprint


def one(app, s, data, plan, run, now):
    position = run.get("position", 0)
    target = run["selection"][position]
    key = target["key"]
    step = plan.steps[-1]
    identity = fingerprint([run["id"], step, key])
    require(identity not in run["items"])
    run["position"] = position + 1
    run["steps"][step] = "working"

    def hold(reason):
        run["holds"].append(dict(key=key, reason=reason))

    view = app.state.profiles.read_in(s)
    records = dialogue.Records(app, lambda: catalogue(app, data, s))
    job, hint = records.locate(key, target["hint"])
    if not job or fingerprint(job) != target["listing"]:
        return hold("Listing changed or withdrawn")
    if getattr(view, "version", None) != run["info"]["profile"]:
        return hold("Profile changed")
    company, group, reason, item = projection.inspect_item(
        app, s, data, view, plan, projection.ledger(s), now, job, hint, key
    )
    if group or company != target["company"]:
        return hold(reason or "Employer identity changed")
    if step == "draft":
        if (
            not item
            or item["proof"]["stamp"] != target["route"]
            or item["attachment"]
            or item["kind"] != "enquiry"
            or not item["recipient"].endswith(".invalid")
        ):
            return hold("Enquiry clearance changed")
        item.update(
            key=identity, status="review", at=now.isoformat(), simulation=True, documents=[]
        )
        review.store_review(run["items"], item, 0)
    elif step == "cv":
        if not confirmed(view):
            return hold("No confirmed CV facts")
        preset = "backend" if "backend" in job["title"].casefold() else "ai"
        try:
            draft = tailoring.plan(
                app, s, data, tailoring.Draft(key=key, hint=hint, preset=preset), view
            )
        except HTTPException:
            return hold("CV evidence unavailable")
        if not draft["blocks"] or draft["jobRevision"] != target["listing"]:
            return hold("CV evidence changed")
        run["items"][identity] = dict(
            key=identity,
            roleKey=key,
            kind="cv",
            schema="studio.v1",
            status="review",
            simulation=True,
            permission="none",
            attachment=None,
            company=job["company"],
            title=job["title"],
            blocks=draft["blocks"],
            binding=draft["binding"],
            profileVersion=view.version,
            revision=1,
            at=now.isoformat(),
        )
    else:
        raise ValueError("unsupported_effect")


class Edit(Strict):
    key: str = Field(pattern="^[a-f0-9]{64}$")
    revision: int = Field(ge=1)
    subject: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")
    body: str = Field(min_length=1, max_length=5000, pattern=r"^[^\r\x00]+$")


def get_run(app, s, rid):
    if len(rid) != 64 or any(c not in "0123456789abcdef" for c in rid):
        raise HTTPException(404)
    occurrences.verify(app, s)
    row = occurrences.fetch(s, rid)
    from app.workbench import recipe

    if any(recipe.blocked(step) for step in row.data["steps"]):
        raise HTTPException(404)
    if "draft" in row.data["steps"] and not review.enabled():
        raise HTTPException(404)
    return row


def install(router, app):
    path = "/automations/runs/{rid}/reviews"

    @router.get(path)
    def inspect(rid: str):
        with app.state.sessions() as s:
            run = get_run(app, s, rid).data
            return dict(run=rid, items=[review.public(v) for v in run["items"].values()])

    @router.post(path)
    def edit(rid: str, body: Edit):
        with app.state.sessions.begin() as s:
            state(s)
            row = get_run(app, s, rid)
            run = deepcopy(row.data)
            saved = run["items"].get(body.key)
            require(saved and saved["kind"] == "enquiry" and saved["revision"] == body.revision)
            item = deepcopy(saved)
            item.update(
                subject=body.subject,
                body=body.body,
                at=now_for(app).isoformat(),
                binding=fingerprint([saved["binding"], body.model_dump()]),
            )
            item["holds"] = ["Draft only. No execution capability for this session."]
            if body.body != item["grounded"] or body.subject not in (
                item["verifiedSubject"],
                item["alternative"],
            ):
                item["holds"].append("Edited wording requires independent review.")
            item["history"] = [
                *saved.get("history", []),
                dict(revision=body.revision, binding=saved["binding"]),
            ][-20:]
            review.store_review(run["items"], item, body.revision)
            row.data = run
            row.version += 1
            return review.public(item)
