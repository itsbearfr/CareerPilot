"""Private editing and review. This module has no execution capability."""

from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.campaigns.prospects import normalized_company
from app.opportunities.identity import legacy_key
from app.workbench.common import Revision, Strict, clock, confirmed, edit, history
from app.workbench.planner import fingerprint
from app.workbench.ranking import tokens


class Request(Revision):
    key: str
    kind: Literal["enquiry", "application", "cover"] = "enquiry"
    action: Literal["preview", "keep", "pause"] = "preview"
    binding: str = ""
    recipient: str = Field("", max_length=250)
    source: str = Field("", max_length=500)
    reason: str = Field("", max_length=300)
    subject: str = Field("", max_length=240, pattern=r"^[^\r\n]*$")
    body: str = Field("", max_length=5000)


def evidence(view, state):
    base = state.get("assistant", {}).get("base_id")
    return (
        next(
            (
                {"version": r.version, "sha256": r.sha256}
                for r in view.resumes
                if r.document_id == base
            ),
            None,
        )
        if view
        else None
    )


def job_for(jobs, key):
    job = next((j for j in jobs if legacy_key(j) == key), None)
    if not job:
        raise HTTPException(409, "listing_changed")
    return job


def prepare(request, job, view, state):
    title, company = job["title"], job["company"]
    route = job.get("route", "manual")
    blocked = (
        job.get("stale") or job.get("closed") or job.get("link_status") in {"removed", "closed"}
    )
    if blocked or (
        request.kind != "cover"
        and (route == "portal_only" or (request.kind == "application" and route != "invited_email"))
    ):
        raise HTTPException(422, "check_official_application_route")
    facts = confirmed(view)
    terms = set(
        tokens(
            title
            + " "
            + (job.get("description") or "")
            + " "
            + " ".join(job.get("required_skills") or [])
        )
    )
    claims = [
        dict(id=f.id, text=f.value, source=f.source)
        for f in facts
        if f.kind in {"project", "skill", "availability"}
        and (f.kind == "availability" or terms.intersection(tokens(f.value)))
    ][:4]
    base = evidence(view, state)
    subject = {
        "enquiry": "Question about ",
        "application": "Application for ",
        "cover": "Interest in ",
    }[request.kind] + title
    goal = (
        "Could you confirm the requirements and next steps?"
        if request.kind == "enquiry"
        else "Thank you for considering my application."
    )
    body = (
        f"Hello {company} team,\n\nI am interested in the {title} position.\n"
        + "".join(f"\n{c['text']}\n" for c in claims)
        + f"\n{goal}\n\nRegards"
    )
    conditions = [
        "Draft only. Capacity for dispatch is zero.",
        "Reply status unknown until monitored.",
    ]
    if request.kind != "cover":
        conditions.append("Recipient suitability and freshness need independent verification.")
    if not base:
        conditions.append("No active CV selected.")
    if request.body or request.subject:
        conditions.append("Manually edited text requires factual review.")
    item = dict(
        key=request.key,
        kind=request.kind,
        company=company,
        route=route,
        subject=request.subject or subject,
        alternative=title + " | " + company,
        body=request.body or body,
        recipient=request.recipient,
        source=request.source,
        reason=request.reason,
        claims=claims,
        attachment=base,
        listing=job["application_url"],
        holds=conditions,
        status="review",
        permission="none",
    )
    item["binding"] = fingerprint([item, job, view.revision if view else None])
    return item


class Notice(Strict):
    event: str
    thread: str
    kind: Literal[
        "accepted",
        "bounce",
        "reply",
        "opt_out",
        "auto",
        "question",
        "interview",
        "assessment",
        "uncertain",
    ]
    observed: str
    deadline: str | None = None


def reconcile(mail, prior, cursor, events):
    if mail.get("cursor") != prior:
        return "resync"
    for notice in events:
        if notice.event in mail.setdefault("seen", {}):
            continue
        mail["seen"][notice.event] = True
        thread = mail.setdefault("threads", {}).setdefault(
            notice.thread, {"history": [], "holds": []}
        )
        thread["history"].append(notice.model_dump())
        if notice.kind == "accepted":
            thread.update(accepted=True, delivery="unknown")
        elif notice.kind != "auto":
            thread["holds"].append(notice.kind)
            if notice.kind in {"question", "interview", "assessment"}:
                thread["suggestion"] = (
                    "Thank you for the update. I will review the details and respond."
                )
    mail["cursor"] = cursor
    return "updated"


def install(router, app):
    from app.dashboard.aurora_data import catalogue

    @router.get("/desk")
    def desk():
        state = history(app)
        local = state.get("workbench", {})
        jobs = [
            dict(
                key=legacy_key(j),
                label=j["company"] + " · " + j["title"],
                route=j.get("route", "manual"),
            )
            for j in catalogue(app, state)
        ]
        return dict(
            jobs=jobs,
            items=list(local.get("drafts", {}).values()),
            referrals=app.state.local_referrals,
            inbox=local.get("mail", {}).get("threads", {}),
        )

    @router.post("/desk")
    def draft(body: Request):
        with edit(app, body.version) as (local, s, row):
            drafts = local.get("drafts", {})
            if body.action == "pause":
                if body.key not in drafts:
                    raise HTTPException(409, "draft_unavailable")
                drafts[body.key]["status"] = "paused"
                return drafts[body.key]
            job = job_for(catalogue(app, row.data), body.key)
            preview = prepare(body, job, app.state.profiles.read_in(s), row.data)
            if body.action == "keep":
                if body.binding != preview["binding"]:
                    raise HTTPException(409, "preview_changed")
                if len(drafts) >= 100 and body.key not in drafts:
                    raise HTTPException(422, "queue_full")
                if any(
                    k != body.key
                    and normalized_company(v["company"]) == normalized_company(job["company"])
                    and v["status"] != "paused"
                    for k, v in drafts.items()
                ):
                    raise HTTPException(409, "company_already_queued")
                preview["at"] = clock().isoformat()
                local.setdefault("drafts", {})[body.key] = preview
            return preview
