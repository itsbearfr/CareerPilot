"""Private local planning state. No live execution ledger, transport or scheduler."""

import re
from copy import deepcopy
from datetime import UTC, datetime

from sqlalchemy import JSON, Integer, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.applications.domain import digest
from app.applications.planning_budget import completed, ledger
from app.matching.application_policy import catalog_policy


class ProductBase(DeclarativeBase):
    pass


class PlanningState(ProductBase):
    __tablename__ = "planning_state"
    __table_args__ = {"schema": "dashboard_local"}
    id: Mapped[str] = mapped_column(String(30), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


def initialize(engine):
    if engine.url.database not in {"careerpilot_test", "careerpilot_mvp_test"}:
        raise ValueError("disposable_product_database_required")
    with engine.begin() as c:
        if c.scalar(text("select current_database()")) != engine.url.database:
            raise ValueError("product_database_mismatch")
        c.execute(text("CREATE SCHEMA IF NOT EXISTS dashboard_local"))
        ProductBase.metadata.create_all(c)


def state(session):
    session.execute(text("SELECT pg_advisory_xact_lock(710051229)"))
    row = session.get(PlanningState, "operator")
    if row is None:
        row = PlanningState(
            id="operator",
            version=1,
            data={
                "saved": [],
                "dismissed": [],
                "packages": [],
                "preferences": {},
                "preference_versions": [],
                "events": [],
                "planning_stopped": True,
                "last_run": None,
            },
        )
        session.add(row)
        session.flush()
    return row


def key(job):
    return digest({"company": job["company"].casefold(), "url": job["application_url"]})


def relevant(job):
    return bool(
        re.search(r"\bintern(?:ship)?\b", job.get("title", ""), re.I)
        and re.search(
            r"software|\bsde\b|\bai\b|\bml\b|machine|deep learning|data scien|python|"
            r"backend|full.?stack|engineer|developer",
            job.get("title", ""),
            re.I,
        )
    )


def jobs(catalog):
    from app.browser.routing import for_job

    result = []
    for j in catalog_policy(catalog):
        routing = for_job(j)
        # New observed hard requirements supersede metadata-only catalog triage.
        # The immutable catalog and historical packages are not rewritten.
        conflicts = routing.get("eligibility_conflicts", [])
        if conflicts:
            j["eligibility"] = "ineligible"
            for evaluation in j.get("matching", []):
                policy = evaluation["application_policy"]
                policy.update(
                    eligibility="ineligible",
                    preparation_permitted=False,
                    eligibility_allows_authorized_submission=False,
                    hard_conflicts=sorted(set(policy["hard_conflicts"] + conflicts)),
                    explanation="Fresh employer requirements conflict with approved profile facts",
                )
        result.append({**j, "key": key(j), "relevant": relevant(j), "portal_route": routing})
    return result


def prepare(data, job, track, reviews, profile, now):
    decision = next(
        (m["application_policy"] for m in job.get("matching", []) if m["track"] == track), None
    )
    if not decision or not decision["preparation_permitted"]:
        raise ValueError("explicit_conflict_or_unevaluated")
    previous = next(
        (p for p in data["packages"] if p["job_key"] == job["key"] and p["track"] == track), None
    )
    review = next((r["package"] for r in reviews if r["url"] == job["application_url"]), {})
    resume = deepcopy(review.get("resume"))
    if not resume:
        resume = next(
            (
                deepcopy(r["package"]["resume"])
                for r in reviews
                if isinstance(r.get("package", {}).get("resume"), dict)
                and r["package"]["resume"].get("family") == job.get("resume_family")
                and r["package"]["resume"].get("status") == "verified"
            ),
            None,
        )
    verified = bool(
        resume
        and resume.get("status") == "verified"
        and resume.get("family") == job.get("resume_family")
        and re.fullmatch(r"[a-f0-9]{64}", resume.get("sha256", ""))
    )
    form = profile.get("forms", {}).get(job["application_url"])
    input_hash = digest({"job": job, "track": track, "profile": profile, "resume": resume})
    if previous and previous.get("input_hash") == input_hash:
        return previous, False
    blockers = [
        "current_form_questions_required",
        "fresh_history_and_capacity_clearance",
        "exact_package_submission_approval",
        "human_attended_careerpilot_authorization",
    ]
    if not verified:
        blockers.append("verified_matching_resume_required")
    answers = deepcopy(review.get("answers", []))
    if form:
        blockers.remove("current_form_questions_required")
        blockers.append("human_runtime_access_and_preview_check")
        answers = []
        candidate = profile.get("candidate", {})
        availability = profile.get("availability", {}).get(track, {})

        def known(field):
            f = candidate.get(field, {})
            return f.get("value") if f.get("status") == "verified" else None

        def available(field):
            f = availability.get(field, {})
            return f.get("value") if f.get("status") == "verified" else None

        availability_text = f"Available from {available('start')}. " if available("start") else ""
        if available("max_hours_per_week"):
            availability_text += f"Up to {available('max_hours_per_week')} hours per week. "
        availability_text += "Other scheduling details to be confirmed before accepting an offer."
        for q in form["questions"]:
            mapping, value = q["mapping"], None
            preserved = (
                profile.get("approved_form_answers", {})
                .get(job["application_url"], {})
                .get(q["key"])
            )
            if mapping in {"full_name", "contact_email"}:
                value = known(mapping)
            elif mapping == "role":
                value = "AI/ML Intern"
            elif mapping == "role_type":
                value = "Internship"
            elif mapping == "area":
                value = "Applied AI"
            elif mapping == "experience":
                value = "Student / Intern" if known("degree") else None
            elif mapping == "availability":
                value = availability_text
            elif mapping == "resume" and verified:
                value = resume.get("filename", "Verified AI résumé")
            elif mapping == "introduction":
                skills = known("skills") or []
                value = (
                    f"I am applying for the {job['title']} opportunity. "
                    + (
                        f"My verified technical skills include {', '.join(skills[:8])}. "
                        if skills
                        else ""
                    )
                    + availability_text
                )
            if q["key"] == "phone" and profile.get("verified_phone"):
                value = profile["verified_phone"]
            if preserved and preserved.get("confirmed"):
                value = preserved["value"]
            blocked = mapping == "personal_confirmation" or (q["required"] and value is None)
            if preserved and preserved.get("confirmed"):
                blocked = False
            if blocked:
                blockers.append("answer:" + q["key"])
            answers.append(
                {
                    "key": q["key"],
                    "label": q["label"],
                    "text": value,
                    "required": q["required"],
                    "requires_confirmation": blocked,
                    "source": "approved_facts_or_truthful_review_draft",
                }
            )
    package = {
        "job_key": job["key"],
        "company": job["company"],
        "title": job["title"],
        "url": job["application_url"],
        "track": track,
        "version": previous["version"] + 1 if previous else 1,
        "owner": "careerpilot",
        "stage": "awaiting_confirmation",
        "kind": "real_opportunity_local_preparation",
        "created_at": now,
        "resume": resume if verified else None,
        "answers": answers,
        "input_hash": input_hash,
        "form_evidence": deepcopy(form),
        "candidate_facts": deepcopy(profile.get("candidate", {})),
        "information_gaps": decision["information_gaps"],
        "blockers": blockers,
        "form_bound": bool(form),
        "submission_authorized": False,
        "evidence": None,
    }
    package["package_hash"] = digest(package)
    if previous:
        data.setdefault("package_history", []).append(previous)
        data["packages"].remove(previous)
    data["packages"].append(package)
    return package, True


def mutate(session, action, expected_version, payload, catalog, reviews, profile):
    row = state(session)
    if row.version != expected_version:
        raise ValueError("stale_version_reload")
    data, now = deepcopy(row.data), datetime.now(UTC).isoformat()
    all_jobs = jobs(catalog)
    selected = next((j for j in all_jobs if j["key"] == payload.get("key")), None)
    if action in {"save", "dismiss", "restore", "prepare"} and selected is None:
        raise ValueError("unknown_opportunity")
    if action in {"save", "dismiss"}:
        field = "saved" if action == "save" else "dismissed"
        data[field] = sorted(set(data[field] + [selected["key"]]))
    elif action == "restore":
        data["dismissed"] = [k for k in data["dismissed"] if k != selected["key"]]
    elif action == "preferences":
        allowed = {
            "track",
            "summer_start",
            "summer_end",
            "college_hours",
            "locations",
            "target_roles",
            "remote_start",
        }
        if set(payload) - allowed or len(str(payload)) > 4000:
            raise ValueError("invalid_preferences")
        if "college_hours" in payload and not 1 <= int(payload["college_hours"]) <= 80:
            raise ValueError("invalid_hours")
        data["preference_versions"].append(
            {
                "version": len(data["preference_versions"]) + 1,
                "at": now,
                "values": deepcopy(payload),
                "status": "proposed_not_verified",
            }
        )
        data["preferences"] = deepcopy(payload)
    elif action == "planning_stop":
        if not isinstance(payload.get("stopped"), bool):
            raise ValueError("invalid_stop")
        data["planning_stopped"] = payload["stopped"]
    elif action in {"prepare", "plan_cycle"}:
        if action == "plan_cycle" and data["planning_stopped"]:
            raise ValueError("local_planning_stopped")
        track = payload.get("track", "summer_2027")
        if track not in {"summer_2027", "six_month_remote"}:
            raise ValueError("invalid_campaign")
        ledger(session)
        targets = (
            [selected]
            if action == "prepare"
            else [
                j
                for j in all_jobs
                if j["relevant"]
                and j["portal_route"]["route"] not in {"hold_uncertain", "restricted_skip"}
                and j["key"] not in data["dismissed"]
                and any(
                    m["track"] == track and m["application_policy"]["preparation_permitted"]
                    for m in j.get("matching", [])
                )
            ][:50]
        )
        for job in targets:
            package, created = prepare(data, job, track, reviews, profile, now)
            if created:
                completed(
                    session,
                    "preparation",
                    job["key"] + ":" + track + ":" + str(package["version"]),
                    package["package_hash"],
                )
        if action == "plan_cycle":
            data["last_run"] = {
                "at": now,
                "prepared_or_existing": len(targets),
                "external_requests": 0,
                "submitted": 0,
            }
    else:
        raise ValueError("unsupported_local_action")
    data["events"].append(
        {
            "action": action,
            "at": now,
            "key": payload.get("key"),
            "version": row.version + 1,
            "external_action": False,
        }
    )
    row.version += 1
    row.data = data
    session.flush()
    return {"version": row.version, **data}


def install(app, sessions, engine, *, profile=None, history=None):
    from fastapi import HTTPException
    from pydantic import BaseModel, ConfigDict, Field

    if not app.state.production_review:
        initialize(engine)
    profile, history = profile or {}, history or {}
    from app.dashboard.workflows import install as install_workflows

    install_workflows(app, sessions, profile)

    class Action(BaseModel):
        model_config = ConfigDict(extra="forbid")
        action: str
        expected_version: int = Field(ge=1)
        payload: dict = Field(default_factory=dict)

    @app.get("/api/product")
    def overview():
        from app.dashboard.independent import readiness

        if hasattr(app.state, "refresh_catalog"):
            app.state.refresh_catalog()
        independent = None if app.state.production_review else readiness(sessions)
        campaign_status = (
            app.state.campaign_status() if hasattr(app.state, "campaign_status") else None
        )
        with sessions.begin() as s:
            row = state(s)
            from app.applications.production import capacity

            current_capacity = capacity(s) if app.state.production_review else None
            return {
                "version": row.version,
                **row.data,
                "jobs": jobs(app.state.catalog),
                "catalog_status": getattr(app.state, "catalog_status", None),
                "profile": profile,
                "history": history,
                "live_enabled": False,
                "production_review": app.state.production_review,
                "production_capacity": current_capacity,
                "production_outreach_stop": campaign_status["outreach_stop"]
                if campaign_status
                else True,
                "operational_status": campaign_status,
                "production_status_source": "current_ledger_read"
                if app.state.production_review
                else "preserved_not_rechecked",
                "policy": "application_policy_v2",
                "independent": independent,
            }

    @app.post("/api/product/actions")
    def action(body: Action):
        try:
            with sessions.begin() as s:
                return mutate(
                    s,
                    body.action,
                    body.expected_version,
                    body.payload,
                    app.state.catalog,
                    app.state.reviews,
                    profile,
                )
        except ValueError as e:
            raise HTTPException(409, str(e)) from None
