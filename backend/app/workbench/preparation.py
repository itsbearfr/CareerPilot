"""Evidence-bound private practice. No model, exam or execution path."""

import os
import re
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.dashboard.ownership import revalidate
from app.models import Application, ApplicationHistory
from app.opportunities.identity import legacy_key
from app.workbench import agenda, tailoring
from app.workbench.common import Revision, confirmed, edit
from app.workbench.insights import instant
from app.workbench.planner import fingerprint

require = agenda.require


def enabled():
    return agenda.enabled() and os.getenv("CAREERPILOT_PREPARATION") == "1"


def terms(job):
    for k, t, _ in tailoring.requirements(job):
        if (
            k != "unclear"
            and re.fullmatch(r"[\w+.#+/-]+(?: [\w+.#+/-]+){0,2}", t)
            and len(t) < 45
            and not re.search("ignore|prompt|instructions|https|submit", t, re.I)
        ):
            yield k, t


def compose(job, facts, notes):
    ai = bool(re.search(r"\b(ai|nlp|ml|data|machine learning)\b", job["title"], re.I))
    rows = tailoring.candidates(job, facts, notes, "ai" if ai else "backend")
    lead = next((r for r in rows if r["field"] == "contribution" and r["score"] > 0), None)
    project = "No matching confirmed project evidence. Choose an example you can verify."
    if lead:
        related = [
            r["original"] for r in rows if r["fact"] == lead["fact"] and r["field"] == "measurement"
        ]
        project = " · ".join([lead["project"], lead["original"], *related])
    skills = {f.value.casefold() for f in facts if f.kind == "skill"}
    needs = list(terms(job))
    required = [v for k, v in needs if k == "required"]
    missing = [v for k, v in needs if k == "required" and v.casefold() not in skills]
    focus = "evaluation and error analysis" if ai else "API validation and database indexing"
    reason = job["title"] + " · " + (", ".join(required[:5]) or "requirements unavailable")
    questions = [
        dict(
            text="How would you separate extraction errors from evaluation errors?"
            if ai
            else "How would you diagnose a slow endpoint before changing its indexes?",
            hint="Name a baseline, a test and an alternative.",
        ),
        dict(
            text="How would you find repeated keys in a stream with limited memory?",
            hint="Compare a set with sorting. Explain the time and space cost.",
        ),
        dict(
            text="Describe a disagreement on a project. What did you personally change?",
            hint="Separate the situation, your contribution and the team's result.",
        ),
        dict(
            text="How did you validate your own project contribution?",
            hint="Use the evidence above. Describe limitations of the measurement.",
        ),
    ]
    return dict(
        summary=reason,
        project=project,
        fact=lead["fact"] if lead else None,
        missing=missing,
        topics=[
            dict(topic=focus, why="Role focus · " + reason),
            dict(
                topic="DSA · hashing and complexity",
                why="Practice for handling repeated inputs, not a known employer requirement.",
            ),
        ],
        questions=questions,
        recruiter=["How is successful work evaluated?", "Which decisions would the intern own?"],
        companyEvidence="Listing only. Employer interview practices are unverified.",
    )


def tasks(now, at, zone, prior=(), cancelled=False):
    today = now.astimezone(ZoneInfo(zone)).date()
    meeting = instant(at)
    day = meeting.astimezone(ZoneInfo(zone)).date() if meeting else None
    short = meeting and meeting - now <= timedelta(hours=1)
    labels = [
        "Review role evidence",
        "Rehearse a project and trade-offs",
        "Check logistics and recruiter questions",
    ]
    if short:
        labels = [
            "Record a reflection and any next steps"
            if meeting <= now
            else "Check time and rehearse a one-minute introduction"
        ]
    result = {v["id"]: dict(v, paused=not v["done"]) for v in prior}
    for i, title in enumerate(labels):
        uid = "short" if short else str(i)
        if uid in result and (result[uid]["manual"] or result[uid]["done"]):
            result[uid]["paused"] = cancelled and not result[uid]["done"]
            continue
        when = (
            max(today, day - timedelta(days=len(labels) - 1 - i))
            if day
            else today + timedelta(days=i)
        )
        result[uid] = dict(
            id=uid, title=title, day=when.isoformat(), done=False, manual=False, paused=cancelled
        )
    return list(result.values())


def demand(jobs, facts, start, end, geo="", role=""):
    unique = {}
    undated = set()
    for j in jobs:
        if (
            geo.casefold() not in str(j.get("location", "")).casefold()
            or role.casefold() not in j["title"].casefold()
        ):
            continue
        key = legacy_key(j)
        at = instant(j.get("observed_at"))
        if not at:
            undated.add(key)
        elif start <= at < end and (key not in unique or not unique[key].get("description")):
            unique[key] = j
    readable = [j for j in unique.values() if str(j.get("description") or "").strip()]
    evidence = {f.value.casefold() for f in facts if f.kind == "skill"}
    known = {
        "sql",
        "python",
        "fastapi",
        "postgresql",
        "nlp",
        "java",
        "redis",
        "javascript",
        "pytorch",
        "excel",
        "react",
        "pandas",
    }
    found = defaultdict(Counter)
    for j in readable:
        tags = {t.casefold(): k for k, t in terms(j)}
        for t in known:
            if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", j["description"], re.I):
                tags.setdefault(t, "mention")
        for t, k in tags.items():
            found[t][k] += 1
    skills = [
        dict(
            label=k,
            count=c.total(),
            required=c["required"],
            preferred=c["preferred"],
            unknownLevel=c["mention"],
            rate=c.total() / len(readable),
            unconfirmed=k not in evidence,
        )
        for k, c in found.items()
    ]
    return dict(
        total=len(unique),
        readable=len(readable),
        unknown=len(unique) - len(readable),
        undated=len(undated - unique.keys()),
        sources=dict(Counter(j.get("source") or "unknown" for j in unique.values())),
        skills=sorted(skills, key=lambda x: (-x["count"], x["label"]))[:30],
        start=start.isoformat(),
        end=end.isoformat(),
        geo=geo,
        role=role,
    )


def context(s, data, view, jobs, role, event="", application=""):
    local = data.get("workbench", {})
    app = s.get(Application, application) if application else None
    if application:
        require(
            app and app.mode == "assisted" and (app.package or {}).get("kind") != "synthetic_demo"
        )
        role = app.job_key
    events = [
        e
        for e in local.get("agenda", {}).values()
        if e["kind"] == "interview"
        and e.get("role")
        and (not role or role == e["role"])
        and (not application or e.get("application") in ("", application))
    ]
    require(event or role, "choose_opportunity")
    if event or len(events) == 1:
        e = next((x for x in events if not event or x["id"] == event), None)
        require(e)
        role = e["role"]
    else:
        require(not events, "choose_round")
        e = {}
    if e.get("application"):
        app = s.get(Application, e["application"])
        require(app and app.job_key == role and app.mode == "assisted")
    job = next((j for j in jobs if legacy_key(j) == role), None)
    require(
        job and not job.get("closed") and job.get("link_status") != "removed", "listing_unavailable"
    )
    if s is not None and app is None and not e.get("review"):
        matches = list(
            s.scalars(
                select(Application)
                .where(Application.job_key == role, Application.mode == "assisted")
                .limit(2)
            )
        )
        if len(matches) == 1 and (matches[0].package or {}).get("kind") != "synthetic_demo":
            app = matches[0]
    attached = None
    if app:
        package = app.package or {}
        if package.get("package_hash") and any(
            h.result.get("package_hash") == package["package_hash"]
            for h in s.scalars(select(ApplicationHistory).filter_by(application_id=app.id))
        ):
            attached = package.get("resume")
    if e.get("review"):
        review = local.get("drafts", {}).get(e["review"], {})
        if review.get("roleKey") == role and review.get("accepted"):
            attached = review.get("attachment")
    docs = [
        dict(version=r.version, sha256=r.sha256, id=r.document_id)
        for r in (view.resumes if view else [])
        if r.document_id and r.sha256
    ]
    link = next(
        (
            d
            for d in docs
            if attached
            and d["sha256"] == attached.get("sha256")
            and str(d["version"]) == str(attached.get("version"))
        ),
        None,
    )
    uid = fingerprint([role, e.get("id") or (app.id if app else "")])
    return dict(
        id=uid,
        job=job,
        role=role,
        event=e,
        docs=docs,
        linked=link,
        application=app.id if app else "",
        stamp=fingerprint([job, e.get("revision"), getattr(view, "version", None), attached, docs]),
    )


def material(ctx, data, view, now, choice, prior=None):
    e = ctx["event"]
    doc = ctx["linked"] or next((d for d in ctx["docs"] if d["id"] == choice), None)
    require(doc or choice == "limited", "choose_resume_or_limited")
    plan = compose(ctx["job"], confirmed(view), data.get("workbench", {}).get("studioNotes", {}))
    previous = prior or {}
    return dict(
        **plan,
        id=ctx["id"],
        role=ctx["role"],
        event=e.get("id"),
        company=ctx["job"]["company"],
        application=ctx["application"],
        review=e.get("review"),
        source=ctx["job"].get("source"),
        round=e.get("round"),
        stamp=ctx["stamp"],
        version=previous.get("version", 0) + 1,
        cv=doc,
        linked=bool(ctx["linked"]),
        tasks=tasks(
            now, e.get("at"), getattr(view, "timezone", None) or "UTC", previous.get("tasks", [])
        ),
        attempts=previous.get("attempts", []),
    )


class Request(Revision):
    action: Literal["inspect", "generate", "task", "answer"] = "inspect"
    event: str = Field("", max_length=100)
    role: str = Field("", max_length=100)
    application: str = Field("", max_length=60)
    choice: str = Field("", max_length=70)
    stamp: str = Field("", max_length=64)
    task: str = Field("", max_length=20)
    title: str = Field("", max_length=150)
    day: str = Field("", max_length=10)
    done: bool = False
    question: int = Field(0, ge=0, le=3)
    answer: str = Field("", max_length=4000)


def rubric(answer):
    return [
        {"criterion": k, "observed": bool(re.search(pattern, answer, re.I))}
        for k, pattern in [
            (
                "Named personal action",
                r"\bI (?:implemented|would|built|tested|used|checked|designed)\b",
            ),
            ("Explained reasoning", r"\b(?:because|trade.off|instead|so that)\b"),
            ("Cited a test or measurement", r"\b(?:tested|measured|benchmark|evaluated|\d+)\b"),
        ]
    ]


def install(router, app):
    from app.dashboard.aurora_data import catalogue

    def guard():
        if not enabled():
            raise HTTPException(404)
        return revalidate()

    @router.post("/preparation")
    def prepare(req: Request):
        owner = guard()
        with edit(app, req.version) as (local, s, row):
            view = app.state.profiles.read_in(s)
            ctx = context(
                s, row.data, view, catalogue(app, row.data, s), req.role, req.event, req.application
            )
            e = ctx["event"]
            now = agenda.now_for(app)
            zone = getattr(view, "timezone", None) or "UTC"
            closed = e.get("state") == "cancelled"
            pack = local.get("packs", {}).get(ctx["id"])
            if req.action != "inspect":
                require(not closed and req.stamp == ctx["stamp"])
            if req.action == "generate":
                versions = local.setdefault("packHistory", {}).setdefault(ctx["id"], [])
                require(len(versions) < 40 and (pack or len(local.get("packs", {})) < 500))
                if pack:
                    versions.append(deepcopy(pack))
                pack = material(ctx, row.data, view, now, req.choice, pack)
                local.setdefault("packs", {})[ctx["id"]] = pack
            if req.action in ("task", "answer"):
                require(pack and pack["stamp"] == ctx["stamp"])
                if req.action == "task":
                    task = next((t for t in pack["tasks"] if t["id"] == req.task), None)
                    try:
                        day = date.fromisoformat(req.day)
                    except ValueError:
                        raise HTTPException(422) from None
                    require(
                        task
                        and req.title
                        and (req.day == task["day"] or day >= now.astimezone(ZoneInfo(zone)).date())
                    )
                    task.update(title=req.title, day=day.isoformat(), manual=True, done=req.done)
                else:
                    require(req.answer)
                    pack["attempts"] = [
                        *pack["attempts"],
                        dict(question=req.question, answer=req.answer, rubric=rubric(req.answer)),
                    ][-20:]
            result = deepcopy(pack)
            if result:
                result["tasks"] = tasks(now, e.get("at"), zone, result["tasks"], closed)
            revalidate(owner)
            return dict(
                id=ctx["id"],
                role=ctx["role"],
                title=ctx["job"]["title"],
                round=e.get("round"),
                docs=ctx["docs"],
                linked=ctx["linked"],
                stamp=ctx["stamp"],
                pack=result,
                cancelled=closed,
                stale=bool(pack and pack["stamp"] != ctx["stamp"]),
                versions=[v["version"] for v in local.get("packHistory", {}).get(ctx["id"], [])],
            )

    @router.get("/skills")
    def skills(days: int = 30, geo: str = "", role: str = ""):
        guard()
        require(1 <= days <= 366 and max(len(geo), len(role)) <= 80)
        now = agenda.now_for(app)
        from app.workbench.common import history

        with app.state.sessions() as s:
            return demand(
                catalogue(app, history(app), s),
                confirmed(app.state.profiles.read_in(s)),
                now - timedelta(days=days),
                now,
                geo,
                role,
            )


def eligible(data, key):
    return [
        e
        for e in data.get("workbench", {}).get("agenda", {}).values()
        if e.get("role") == key
        and e["kind"] == "interview"
        and e["state"] in {"confirmed", "rescheduled"}
    ]


def background(app, s, row, run):
    """Rehearse a pack only for an already reviewed, unchanged choice."""
    from app.dashboard.aurora_data import catalogue

    require(enabled())
    now = agenda.now_for(app)
    view = app.state.profiles.read_in(s)
    jobs = catalogue(app, row.data, s)
    run["packs"] = []
    for target in run["selection"]:
        events = eligible(row.data, target["key"])
        if len(events) == 1:
            e = events[0]
            ctx = context(s, row.data, view, jobs, target["key"], e["id"])
            prior = row.data["workbench"].get("packs", {}).get(ctx["id"])
            if (
                prior
                and prior["stamp"] == ctx["stamp"]
                and fingerprint(ctx["job"]) == target["listing"]
                and e["revision"] == target["roundRevision"]
                and prior["version"] == target["packVersion"]
            ):
                choice = (prior.get("cv") or {}).get("id") or "limited"
                pack = material(ctx, row.data, view, now, choice, prior)
                pack.update(attempts=[], simulation=True, kind="interview")
                run["items"][ctx["id"]] = pack
                run["packs"].append(e["id"])
                continue
        run["holds"].append(
            dict(key=target["key"], reason="Review the current round and CV choice first")
        )
    run["steps"]["interview"] = "done" if run["packs"] else "held"
