"""Workspace-local review revisions. No send authority in this module."""

import os
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.applications.domain import digest
from app.campaigns.contact_verification import effective, official
from app.campaigns.prospects import normalized_company, select_contact
from app.models import Outreach, RecruiterContact
from app.opportunities.search import listing_text
from app.outreach.execution_domain import Asset, sha
from app.repositories.planning import PlanningState, state
from app.workbench import dialogue, drafts
from app.workbench.common import Revision, clock, confirmed
from app.workbench.constraints import Policy
from app.workbench.planner import fingerprint
from app.workbench.ranking import Spec, active_track
from app.workbench.simulation import remaining, runtime


def enabled():
    return os.getenv("CAREERPILOT_AURORA_OUTREACH", "1") != "0"


class Review(Revision):
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,100}$")
    turn: str | None = Field(None, max_length=80)
    action: Literal["inspect", "save", "pause", "withdraw", "propose"] = "inspect"
    operation: str | None = Field(None, pattern=r"^[a-zA-Z0-9_-]{16,80}$")
    revision: int = Field(0, ge=0)
    binding: str = Field("", max_length=64)
    subject: str | None = Field(None, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")
    body: str | None = Field(None, min_length=1, max_length=5000, pattern=r"^[^\r\x00]+$")
    recipient: str | None = Field(None, max_length=254, pattern=r"^[^\s,;<>]*$")
    document: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    role: str = Field("", max_length=100)
    location: str = Field("", max_length=100)
    calendar: Literal["", "weekdays", "all_days"] = ""


def require(value, code="review_changed"):
    if not value:
        raise HTTPException(409, code)


def original(app, data, view, doc):
    entry = data.get("assistant", {}).get("documents", {}).get(doc, {})
    resume = next((r for r in view.resumes if r.document_id == doc), None) if view else None
    require(
        resume
        and resume.sha256 == doc
        and entry.get("sha256") == doc
        and entry.get("file") == doc + ".pdf"
        and entry.get("kind") == "cv",
        "document_unavailable",
    )
    try:
        path = app.state.assistant.download(doc, "original")
        require(
            path.name == doc + ".pdf" and 0 < path.stat().st_size <= 5000000, "document_changed"
        )
        raw = path.read_bytes()
    except (ValueError, OSError):
        raise HTTPException(409, "document_changed") from None
    require(raw.startswith(b"%PDF-") and sha(raw) == doc, "document_changed")
    asset = Asset(filename="resume.pdf", sha256=doc, size_bytes=len(raw))
    return dict(
        **asset.model_dump(), version=resume.version, base=data["assistant"].get("base_id") == doc
    ), raw


def current(at, now, age):
    try:
        return timedelta(0) <= now - datetime.fromisoformat(at) < age
    except (ValueError, TypeError):
        return False


def contact(s, data, job, view, now, application, holds):
    company = job["company"]
    contacts = list(
        s.scalars(
            select(RecruiterContact)
            .where(
                RecruiterContact.company_key.in_(
                    [digest(company), digest(normalized_company(company))]
                )
            )
            .limit(2)
        )
    )
    if len(contacts) != 1:
        holds.append("Conflicting contacts." if contacts else "No verified professional contact.")
        return {}
    c = effective(contacts, data.get("contact_verification", {}))[0]
    proof = c.details.get("professional_verification", {})
    prospect = c.details.get("prospect", {})
    domain = c.email.rsplit("@", 1)[-1]
    purpose = proof.get("purpose")
    reason = prospect.get("relevance_sentence")
    observed = proof.get("observed_at")
    skills = {f.value.casefold() for f in confirmed(view) if f.kind == "skill"}
    matched = [x for x in prospect.get("relevant_candidate_skills", []) if x.casefold() in skills]
    if c.opted_out or c.details.get("suppressed"):
        holds.append("Recipient suppressed.")
    if s.scalar(select(Outreach.id).where(Outreach.company_key == c.company_key).limit(1)):
        holds.append("Prior correspondence requires review.")
    if not current(observed, now, timedelta(days=1)):
        holds.append("Contact evidence is stale or missing.")
    if (
        not select_contact([c])
        or not official(proof.get("source_url") or "", domain)
        or prospect.get("company") != company
        or not reason
        or not prospect.get("relevance_evidence_sha256")
        or not matched
        or prospect.get("eligibility_conflict")
        or prospect.get("candidate_fee")
    ):
        holds.append("Professional purpose, employer identity or relevance unverified.")
    if application:
        if (
            purpose != "current_job_invitation"
            or not job.get("invitation")
            or not job.get("instructions")
            or job.get("advertised_email") != c.email
            or proof.get("listing") != job.get("application_url")
        ):
            holds.append("Exact advertised invitation and instructions required.")
    elif purpose not in {"welcomed_professional_enquiry", "employment_enquiry", "hiring_inbox"}:
        holds.append("Enquiry permission unverified.")
    check = c.details.get("clearance", {})
    if (
        not current(check.get("checked_at"), now, timedelta(hours=1))
        or check.get("recipient") != c.email
        or check.get("company_domain") != domain
        or check.get("professional") is not True
        or check.get("opt_out") is not False
        or check.get("source_evidence_sha256") != proof.get("evidence_sha256")
        or check.get("prior_correspondence") is not False
    ):
        holds.append("Fresh correspondence and opt-out clearance required.")
    return dict(
        id=c.id,
        recipient=c.email,
        domain=domain,
        source=proof.get("source_url"),
        observed=observed,
        reason=reason,
        purpose=purpose,
        skills=matched,
        clearance=check,
        stamp=fingerprint([proof, prospect, check, c.opted_out]),
    )


def source_turn(data, turn, key, job, view):
    if not turn:
        return None
    source = next(
        (x for x in data.get("assistant", {}).get("chat", []) if x.get("id") == turn), None
    )
    require(source, "source_turn_unavailable")
    a = source["answer"]
    require(
        a.get("aurora_draft")
        and a.get("mode") == "aurora_local"
        and (a.get("aurora_context") or {}).get("key") == key
        and a.get("local_role_stamp") == fingerprint(job)
        and a.get("profileVersion") == getattr(view, "version", None),
        "source_preview_changed",
    )
    return source


def documents(data, view):
    assistant = data.get("assistant", {})
    return (
        [
            dict(
                id=r.document_id, version=r.version, base=assistant.get("base_id") == r.document_id
            )
            for r in view.resumes
            if assistant.get("documents", {}).get(r.document_id, {}).get("file")
            == r.document_id + ".pdf"
        ]
        if view
        else []
    )


def render(app, s, data, view, req, old=None, *, selected=None, instant=None):
    from app.dashboard.aurora_data import catalogue
    from app.dashboard.ownership import revalidate

    demo = runtime(app, s)
    now = instant or (demo.now if demo else clock())
    local = data.get("workbench", {})
    key = old["roleKey"] if old else req.key
    turn = old["turn"] if old else req.turn
    watch = key.startswith("watch-")
    hint = old.get("hint", -1) if old else -1
    if watch:
        company = drafts.watched(local).get(key)
        require(company, "watch_changed")
        job = dict(company=company["company"], title="Internship enquiry", route="company")
    elif selected is not None:
        from app.opportunities.identity import legacy_key

        job, hint = selected
        require(legacy_key(job) == key, "listing_changed")
    else:
        records = dialogue.Records(app, lambda: catalogue(app, data, s))
        job, hint = records.locate(key, hint)
        require(job, "listing_changed")
    source = source_turn(data, turn, key, job, view) if not old else None
    stamp = fingerprint(job)
    holds = []
    route = job.get("route")
    invited = route == "invited_email"
    if old and old["listingStamp"] != stamp:
        holds.append("Listing evidence changed. Start a fresh review.")
    if not watch:
        policy = Policy(Spec(), confirmed(view), view, active_track(view), now, None)
        decision = policy.assess(job, listing_text(job))
        if (
            job.get("aggregator")
            or job.get("source") == "freehire"
            or job.get("stale")
            or job.get("closed")
            or job.get("link_status") in {"removed", "closed"}
            or (job.get("portal_route") or {}).get("route") == "portal_only"
            or not (invited or route == "email" and job.get("accepts_enquiries") is True)
            or decision.held
            or decision.blocked
        ):
            holds.append("Check the original employer or portal in Discover. No email route.")
            holds.extend(decision.blocked + decision.held)
    prohibited = bool(holds)
    proof = contact(s, data, job, view, now, invited, holds) if not holds else {}
    prohibited = prohibited or (invited and bool(holds))
    if old and old["profileVersion"] != getattr(view, "version", None):
        holds.append("Profile changed. Start a fresh review.")
    company = job["company"]
    title = job["title"]
    kind = "application" if invited else "enquiry"
    template = drafts.Request(key=key, version=req.version, kind=kind)
    if prohibited:
        base = dict(subject="", body="", alternative="", claims=[])
    elif watch:
        base = drafts.enquiry(template, company={"company": company}, view=view, state=data)
    else:
        base = drafts.prepare(template, job, view, data)
    preview = source["answer"]["aurora_draft"] if source else {}
    thread = source.get("conversation_id") if source else (old or {}).get("thread")
    claims = base["claims"]
    if preview and not invited and not prohibited:
        base.update(subject=preview["subject"], body=preview["body"])
    if old and old.get("origin") and not prohibited:
        if old.get("turn"):
            base.update(old["origin"])
    cover = ""
    if not prohibited and not watch:
        cover = drafts.prepare(template.model_copy(update={"kind": "cover"}), job, view, data)[
            "body"
        ]
    origin = dict(subject=base["subject"], body=base["body"])
    grounded = origin["body"]
    if not prohibited and proof.get("reason"):
        context = proof["reason"]
        if preview or (old and old.get("turn")):
            context += "".join("\n" + v["text"] for v in claims)
        for w in view.windows if view else []:
            if w.confirmed and w.start and w.end and w.track == active_track(view):
                line = f"I am available from {w.start} to {w.end}."
                claims.append(dict(text=line, id=w.track, source="Confirmed availability"))
                context += "\n" + line
                break
        grounded = grounded.replace("Hello,", f"Hello {company} team,", 1)
        greeting, separator, main = grounded.partition("\n\n")
        grounded = greeting + "\n\n" + context + separator + main
    subject = req.subject or origin["subject"]
    body = req.body or grounded
    if prohibited:
        subject = body = ""
    elif subject not in (origin["subject"], base["alternative"]) or body != grounded:
        holds.append("Unsupported changes. Restore verified wording before approval.")
    recipient = proof.get("recipient", "")
    if req.recipient is not None and req.recipient != recipient:
        holds.append("Manual contact correction needs independent verification.")
        recipient = req.recipient
    if old and old.get("recipient") != recipient and req.recipient is None:
        holds.append("Recipient changed. Review the new evidence explicitly.")
    if drafts.company_busy(local.get("drafts", {}), company, req.key):
        holds.append("Company already queued or contacted.")
    attachment = None
    if req.document:
        attachment, _ = original(app, data, view, req.document)
        # A registered Studio copy is historical after its evidence changes.
        from app.workbench import tailoring

        studio = [
            v
            for v in local.get("studioExports", {}).values()
            if v["files"]["pdf"]["sha256"] == req.document
        ]
        if studio:
            for export in studio:
                try:
                    item = tailoring.saved(local, export["version"])
                    tailoring.validated(app, s, data, item, view)
                    break
                except HTTPException:
                    continue
            else:
                holds.append("Attachment source changed. Review a new export.")
    if invited and not attachment:
        holds.append("The invited application requires a reviewed PDF.")
    if not demo:
        holds.append("Draft only. No execution capability for this session.")
    scope = dict(
        role=req.role or title,
        location=req.location or job.get("location", ""),
        proposal=bool(req.role or req.location or req.calendar),
        calendar=req.calendar,
        mode="draft_only",
        version=(old or {}).get("revision", 0) + 1,
    )
    if req.calendar:
        from app.campaigns.followups import DAILY_POLICY, POLICY

        policy = DAILY_POLICY if req.calendar == "all_days" else POLICY
        scope["followup"] = dict(
            days=policy["days_from_original"],
            maximum=policy["max_followups"],
            zone="Asia/Kolkata",
            window=[f"{policy[k]:02d}:00" for k in ("hour_start_ist", "hour_end_ist")],
            monitorSeconds=policy["monitor_max_age_seconds"],
            perCycle=policy["max_per_cycle"],
        )
    if scope["proposal"]:
        holds.append("Scope proposal only. No campaign was changed.")
    expiry = None
    checked = proof.get("clearance", {}).get("checked_at")
    if current(checked, now, timedelta(hours=1)):
        expiry = (datetime.fromisoformat(checked) + timedelta(hours=1)).isoformat()
    item = dict(
        schema="outreach.v1",
        roleKey=key,
        turn=turn,
        thread=thread,
        listingStamp=stamp,
        listingAt=job.get("observed_at"),
        route=route or "unknown",
        company=company,
        title=title,
        kind=kind,
        proof=proof,
        recipient=recipient,
        source=proof.get("source"),
        reason=proof.get("reason"),
        sender=demo.sender if demo else None,
        subject=subject,
        body=body,
        alternative=base["alternative"],
        origin=origin,
        verifiedSubject=origin["subject"],
        grounded=grounded,
        cover=cover,
        claims=claims,
        profileVersion=getattr(view, "version", None),
        instruction=job.get("instructions"),
        invitation=job.get("invitation"),
        attachment=attachment,
        optional=not invited,
        scope=scope,
        expires=expiry,
        permission="none",
        simulation=bool(demo),
        owner=revalidate(),
        holds=holds,
    )
    item["binding"] = fingerprint([item, req.key, req.revision])
    item.update(hint=hint, remaining=remaining(demo, s), documents=documents(data, view))
    return item


def tracking(v):
    m = v.get("timeline", {})
    event = m.get("events", [])
    label = event[-1]["category"].replace("_", " ") if event else "No reply confirmed"
    return f"Simulation · {label} · {m.get('decision', 'Hold for review')}"


def changes(old, fresh):
    return [
        k
        for k in (
            "sender",
            "recipient",
            "subject",
            "body",
            "attachment",
            "proof",
            "claims",
            "profileVersion",
            "listingStamp",
            "roleKey",
            "company",
            "kind",
            "turn",
            "thread",
            "holds",
            "expires",
            "grounded",
            "simulation",
            "owner",
        )
        if old.get(k) != fresh.get(k)
    ]


def reviews(local):
    return {k: v for k, v in local.get("drafts", {}).items() if v.get("schema") == "outreach.v1"}


def public(item):
    return {
        k: v for k, v in item.items() if k not in {"owner", "approval", "claim", "hint", "origin"}
    }


def store_review(records, item, revision):
    """Apply the same non-authorizing revision rule in either private queue."""
    for field in ("approval", "operationId", "approvedUntil", "packageHash", "rawHash"):
        item.pop(field, None)
    item["revision"] = revision + 1
    records[item["key"]] = item


def install(router, app):
    from app.workbench import handoff, mail_review

    mail_review.install(router, app)
    handoff.install(router, app)

    @router.get("/outreach")
    def queue():
        if not enabled():
            raise HTTPException(404)
        with app.state.sessions() as s:
            row = s.get(PlanningState, "operator")
            local = (row.data if row else {}).get("workbench", {})
            demo = runtime(app, s)
            return dict(
                items=handoff.projects(s, demo, reviews(local).values()),
                watch=[dict(key=k, company=v["company"]) for k, v in drafts.watched(local).items()],
                activeReviews=len(drafts.pending_reviews(local)),
                simulation=bool(demo),
                version=row.version if row else 1,
            )

    @router.post("/outreach")
    def update(req: Review):
        if not enabled():
            raise HTTPException(404)
        inspecting = req.action == "inspect"
        with app.state.sessions.begin() as s:
            row = s.get(PlanningState, "operator") if inspecting else state(s)
            data = row.data if row else {}
            local = deepcopy(data.get("workbench", {}))
            records = local.setdefault("drafts", {})
            old = reviews(local).get(req.key)
            logged = local.get("review_receipts", {})
            payload = fingerprint(req.model_dump())
            if req.operation in logged:
                receipt = logged[req.operation]
                require(receipt["payload"] == payload, "operation_conflict")
                return public(records[receipt["id"]])
            require(req.version == (row.version if row else 1), "reload_workspace")
            require(inspecting or req.operation, "operation_required")
            if old:
                require(req.revision == old["revision"] and old["status"] in {"paused", "review"})
            if req.action in {"pause", "withdraw"}:
                require(old)
                item = deepcopy(old)
                item.update(status="paused" if req.action == "pause" else "withdrawn")
            else:
                view = app.state.profiles.read_in(s)
                item = render(app, s, data, view, req, old)
                if old:
                    item["changedFields"] = changes(old, item)
                if inspecting:
                    return public(item)
                require(item["body"], "manual_route_only")
                require(req.binding == item["binding"], "evidence_changed")
                if not old and req.turn:
                    require(
                        not any(record.get("turn") == req.turn for record in records.values()),
                        "proposal_already_reviewed",
                    )
                require(
                    not drafts.company_busy(records, item["company"], req.key),
                    "company_already_queued",
                )
                require(old or len(records) < 100, "queue_full")
                key = req.key if old else "review-" + req.operation
                require(old or key not in records)
                item.update(
                    key=key,
                    status="review",
                    at=(runtime(app, s).now if item["simulation"] else clock()).isoformat(),
                )
                if req.action == "propose" and not item["scope"]["proposal"]:
                    item["holds"].append("Scope proposal only. No campaign was changed.")
                if old:
                    if old.get("attachment"):
                        local.setdefault("studioAttachmentHistory", {}).setdefault(
                            old["key"], []
                        ).append(
                            dict(
                                revision=old["revision"],
                                attachment=old["attachment"],
                                binding=old["binding"],
                                packageHash=old.get("packageHash"),
                            )
                        )
            if old:
                item["history"] = [
                    *old.get("history", []),
                    dict(
                        action=req.action,
                        priorStatus=old["status"],
                        status=item["status"],
                        at=(
                            runtime(app, s).now
                            if item["simulation"] and runtime(app, s)
                            else clock()
                        ).isoformat(),
                        revision=old["revision"],
                        binding=old["binding"],
                        scope=old["scope"],
                        attachment=old.get("attachment"),
                        packageHash=old.get("packageHash"),
                    ),
                ][-20:]
            store_review(records, item, req.revision)
            logged[req.operation] = dict(payload=payload, id=item["key"])
            local["review_receipts"] = dict(list(logged.items())[-300:])
            row.data = {**data, "workbench": local}
            row.version += 1
            return public(item)
