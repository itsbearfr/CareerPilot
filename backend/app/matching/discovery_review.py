"""Evidence-bound, offline real-listing triage. No action or provider dispatch surface."""

import hashlib
import re
from datetime import date, datetime
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, HttpUrl, model_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.applications.domain import digest
from app.applications.preparation import PreparedAnswer, Question
from app.matching.engine import match
from app.matching.inputs import PrivateBundle
from app.matching.schemas import JobRequirements, MatchRequest, StrictModel
from app.models import DiscoveryRun, Job


def canonical_url(value):
    p = urlsplit(str(value))
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.port:
        raise ValueError("public_https_url_required")
    if p.hostname in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("public_https_url_required")
    query = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in {"gh_src", "ref"}
    ]
    return urlunsplit(
        (
            "https",
            p.hostname.lower(),
            p.path.rstrip("/") or "/",
            urlencode(sorted(query)),
            p.fragment,
        )
    )


class ReviewListing(StrictModel):
    source: Literal[
        "greenhouse", "lever", "ashby", "official", "yc", "repository", "freehire", "github_tracker"
    ]
    board: str = Field(min_length=1, max_length=100)
    external_id: str = Field(min_length=1, max_length=100)
    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    location: str | None = None
    source_url: HttpUrl
    application_url: HttpUrl
    observed_at: datetime
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    requirements: JobRequirements
    season: Literal["summer_2027", "summer_2026", "winter_2027"] | None = None
    season_quote: str | None = None
    remote_conditional_quote: str | None = None
    cross_post_group: str | None = None
    cross_post_quote: str | None = None
    link_status: Literal["listed", "form_verified", "login_required", "unverified", "closed"]
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def source_bound(self):
        canonical_url(self.source_url)
        canonical_url(self.application_url)
        if self.observed_at.tzinfo is None:
            raise ValueError("aware_observation_required")
        if self.requirements.requirements_reviewed:
            raise ValueError("automated_review_cannot_claim_human_review")
        if self.season is not None and not self.season_quote:
            raise ValueError("season_evidence_required")
        if self.cross_post_group and not self.cross_post_quote:
            raise ValueError("cross_post_evidence_required")
        for quote in [self.season_quote, self.remote_conditional_quote, self.cross_post_quote]:
            if quote is not None and quote not in self.requirements.description:
                raise ValueError("review_quote_not_in_source")
        fields = self.requirements.model_dump()
        for key, value in fields.items():
            if key in {
                "job_ref",
                "description",
                "evidence",
                "requirements_reviewed",
                "unresolved_requirements",
                "growth_evidence",
            }:
                continue
            if (
                value is not None
                and value != []
                and not (key == "remote_worldwide" and value is False)
                and key not in self.requirements.evidence
            ):
                raise ValueError("typed_requirement_requires_quote")
        return self

    def identity(self):
        return digest(
            {
                "company": self.company.casefold().strip(),
                "canonical_url": canonical_url(self.application_url),
            }
        )


def deduplicate(listings):
    groups = {}
    for item in listings:
        groups.setdefault(item.identity(), []).append(item)
    selected, duplicates = [], []
    for key, rows in groups.items():
        # Prefer the first primary observation; never let a cross-post silently replace it.
        selected.append(rows[0])
        if len(rows) > 1:
            duplicates.append(
                {
                    "identity": key,
                    "observations": len(rows),
                    "source_urls": [str(r.source_url) for r in rows],
                }
            )
    return selected, duplicates


def known_skills(candidate):
    skills = {s.casefold() for s in candidate.skills.known() or []}
    aliases = {
        "c/c++": {"c", "c++"},
        "data structures and algorithms": {"data structures", "algorithms", "dsa"},
        "multi-agent systems": {"agentic ai", "multi-agent systems"},
        "nlp": {"natural language processing"},
        "rag": {"retrieval-augmented generation"},
    }
    for skill, values in aliases.items():
        if skill in skills:
            skills.update(values)
    return skills


def priority(score):
    return (
        "high_priority"
        if score >= 80
        else "worth_applying"
        if score >= 65
        else "manual_review"
        if score >= 50
        else "skip"
    )


def preferred_track(listing):
    if listing.season == "summer_2027":
        return "summer_2027"
    if listing.requirements.duration_months == 6 or listing.requirements.work_mode == "remote":
        return "six_month_remote"
    return "summer_2027"


def evaluate(listing: ReviewListing, bundle: PrivateBundle, as_of: date):
    c, campaign, j = bundle.candidate, bundle.campaign, listing.requirements
    # Preserve the old, stricter human-review gate; triage is a separate advisory score.
    legacy = match(
        MatchRequest(candidate=c, campaign=campaign, job=j, as_of=as_of, duplicate_known=None)
    )
    fail, unknown = [], ["human_requirement_review", "live_application_history_unchecked"]
    if j.domain is None:
        unknown.append("domain_unconfirmed")
    elif j.domain not in campaign.domains:
        fail.append("outside_target_domains")
    if j.is_open is False or listing.link_status == "closed":
        fail.append("closed")
    elif j.is_open is not True or listing.link_status == "unverified":
        unknown.append("opening_status_unconfirmed")
    if j.deadline and as_of > j.deadline:
        fail.append("deadline_passed")
    if j.is_internship is not True:
        unknown.append("internship_type")
    if campaign.paid_only and j.paid is False:
        fail.append("unpaid")
    elif campaign.paid_only and j.paid is None:
        unknown.append("stipend_unconfirmed")
    if j.graduation_years is not None:
        if c.graduation_year.known() is None:
            unknown.append("graduation_year")
        elif c.graduation_year.known() not in j.graduation_years:
            fail.append("graduation_year_mismatch")
    degree = (c.degree.known() or "").casefold()
    undergraduate = any(s in degree for s in ["b.tech", "btech", "bachelor", "b.e."])
    if j.degrees and undergraduate and not any(d in {"bachelor", "any"} for d in j.degrees):
        fail.append("advanced_degree_required")
    if listing.season == "summer_2026":
        fail.append("past_season")
    if campaign.track == "summer_2027":
        if listing.season == "winter_2027":
            fail.append("winter_not_summer")
        elif listing.season != "summer_2027":
            unknown.append("summer_2027_intake_unconfirmed")
    else:
        if j.work_mode in {"onsite", "hybrid"} and not listing.remote_conditional_quote:
            fail.append("six_month_campaign_requires_remote")
        if j.duration_months is not None and j.duration_months != 6:
            fail.append("six_month_duration_mismatch")
        elif j.duration_months is None:
            unknown.append("six_month_duration_unconfirmed")
    if listing.remote_conditional_quote:
        unknown.append("remote_exception_requires_employer_confirmation")
    if j.work_mode == "remote":
        if j.remote_countries and c.residence_country.known() not in j.remote_countries:
            fail.append("remote_country_excluded")
        elif not j.remote_countries and not j.remote_worldwide:
            unknown.append("remote_country_unconfirmed")
    elif j.work_mode in {"onsite", "hybrid"}:
        if not c.onsite_countries.known() or j.work_country not in c.onsite_countries.known():
            unknown.append("onsite_or_relocation_confirmation")
    else:
        unknown.append("work_mode_unconfirmed")
    if not j.work_country or j.work_country not in (c.authorized_countries.known() or []):
        unknown.append("work_authorization_and_sponsorship_unconfirmed")
    availability = c.availability.get(campaign.track)
    if not availability or not availability.start.known() or not availability.end.known():
        unknown.append("candidate_exact_dates")
    if not availability or not availability.max_hours_per_week.known():
        unknown.append("candidate_weekly_hours")
    if (
        availability
        and j.start
        and availability.start.known()
        and availability.start.known() > j.start
    ):
        fail.append("start_before_available")
    if not j.start or not j.end:
        unknown.append("employer_exact_dates")
    if not j.hours_per_week and not j.hours_per_day:
        unknown.append("employer_hours")
    if availability:
        for field, candidate_field in [
            ("end", "end"),
            ("hours_per_week", "max_hours_per_week"),
            ("hours_per_day", "max_hours_per_day"),
            ("duration_months", "duration_months"),
        ]:
            required, available = getattr(j, field), getattr(availability, candidate_field).known()
            if required is not None and available is not None and available < required:
                fail.append(field + "_exceeds_availability")
    skills = known_skills(c)
    target = {s.casefold() for s in j.mandatory_skills + j.preferred_skills}
    missing = sorted(s for s in j.mandatory_skills if s.casefold() not in skills)
    if missing:
        unknown.append("mandatory_skills_need_confirmation")
    unknown.extend(j.unresolved_requirements)
    w = campaign.weights
    education = 0.5 if j.degrees and "advanced_degree_required" not in fail else 0
    education += (
        0.5 if j.graduation_years and c.graduation_year.known() in j.graduation_years else 0
    )
    geography = bool(
        j.work_mode == "remote"
        and not listing.remote_conditional_quote
        and (j.remote_worldwide or c.residence_country.known() in (j.remote_countries or []))
    )
    dates_fit = bool(
        availability
        and j.start
        and j.end
        and availability.start.known()
        and availability.end.known()
        and availability.start.known() <= j.start
        and availability.end.known() >= j.end
    )
    hours_fit = bool(
        availability
        and j.hours_per_week
        and availability.max_hours_per_week.known()
        and availability.max_hours_per_week.known() >= j.hours_per_week
    )
    breakdown = {
        "skills": round(w["skills"] * len(skills & target) / len(target)) if target else 0,
        "domain": w["domain"] if j.domain in campaign.domains else 0,
        "education": round(w["education"] * education),
        "availability": round(w["availability"] * (geography + dates_fit + hours_fit) / 3),
        "growth": w["growth"] if j.growth_evidence else 0,
    }
    score = sum(breakdown.values())
    status = "ineligible" if fail else "uncertain" if unknown else "eligible"
    return {
        "eligibility": status,
        "advisory_score": score,
        "score_breakdown": breakdown,
        "score_category": priority(score),
        "action": "skip" if fail or score < 50 else "manual_review",
        "hard_failures": sorted(set(fail)),
        "unknowns": sorted(set(unknown)),
        "missing_skills": missing,
        "confidence": "source_grounded_provisional",
        "legacy_eligibility": legacy.eligibility,
        "legacy_score": legacy.score,
        "submission_authorized": False,
    }


def answers_for_review(bundle, questions: list[Question]):
    bank = {a.question: a for a in bundle.answers}
    answers = []
    for q in questions:
        saved = bank.get(q.text)
        result = PreparedAnswer(key=q.key, text=None, blocker="unverified_answer")
        personal = re.search(
            r"\b(consent|attest|sponsor|sponsorship|authorized|relocate|disability|gender|race|nationality)\b",
            q.text,
            re.I,
        )
        if (
            q.requires_confirmation
            or personal
            or saved
            and saved.category == "personal_confirmation"
        ):
            result.blocker = "personal_confirmation_required"
        elif q.candidate_field:
            fact = getattr(bundle.candidate, q.candidate_field)
            if fact.known() is not None:
                value = fact.known()
                result.text = ", ".join(value) if isinstance(value, list) else str(value)
                result.evidence, result.blocker = fact.evidence, None
        elif saved and saved.answer.known() is not None:
            if saved.category == "fact" and not re.search(r"\[.+?\]|\{.+?\}", saved.answer.value):
                result.text, result.evidence, result.blocker = (
                    saved.answer.value,
                    saved.answer.evidence,
                    None,
                )
            else:
                result.blocker = "template_requires_review"
        answers.append(result)
    return answers


class ReviewPackage(StrictModel):
    mode: Literal["isolated_discovery_review"] = "isolated_discovery_review"
    version: int = Field(ge=1)
    job_identity: str
    campaign_ref: str
    candidate_input_hash: str
    listing_hash: str
    decision: dict
    preparation_owner: Literal["careerpilot"] = "careerpilot"
    review_owner: Literal["manual"] = "manual"
    future_submission_owner: Literal["bear"] = "bear"
    submission_authorized: Literal[False] = False
    queue_publish_authorized: Literal[False] = False
    question_origin: Literal["review_template_not_employer_form"] = (
        "review_template_not_employer_form"
    )
    resume: dict | None
    answers: list[PreparedAnswer]
    blockers: list[str]
    created_at: datetime
    package_hash: str = ""

    def content_hash(self):
        return digest(self.model_dump(mode="json", exclude={"package_hash"}))


def prepare_review(
    listing,
    bundle,
    decision,
    questions,
    resume,
    resume_bytes,
    now,
    version=1,
    application_policy=None,
):
    if decision != evaluate(listing, bundle, now.date()):
        raise ValueError("matching_decision_changed")
    if application_policy is not None:
        from app.matching.application_policy import evaluate_application

        if application_policy != evaluate_application(listing, bundle, now.date()):
            raise ValueError("application_policy_changed")
        if not application_policy["preparation_permitted"]:
            raise ValueError("unsuitable_listing_cannot_be_packaged")
    elif decision["eligibility"] == "ineligible" or decision["advisory_score"] < 50:
        raise ValueError("unsuitable_listing_cannot_be_packaged")
    blockers = list(decision["unknowns"]) if application_policy is None else []
    if resume is not None:
        expected_family = (
            "ai"
            if listing.requirements.domain
            in {
                "AI Engineering",
                "Applied AI",
                "ML",
                "Deep Learning",
                "Generative AI",
                "LLM Engineering",
                "AI Agents",
                "Data Science",
            }
            else "sde"
        )
        if (
            resume.get("family") != expected_family
            or resume.get("status") != "verified"
            or hashlib.sha256(resume_bytes).hexdigest() != resume.get("sha256")
        ):
            raise ValueError("verified_resume_integrity_required")
    else:
        blockers.append("appropriate_verified_resume_missing")
    answers = answers_for_review(bundle, questions)
    blockers += [a.key + ":" + a.blocker for a in answers if a.blocker]
    package = ReviewPackage(
        version=version,
        job_identity=listing.identity(),
        campaign_ref=bundle.campaign.campaign_id,
        candidate_input_hash=digest(bundle.model_dump(mode="json")),
        listing_hash=digest(listing.model_dump(mode="json")),
        decision=decision,
        resume=resume,
        answers=answers,
        blockers=sorted(set(blockers)),
        created_at=now,
    )
    package.package_hash = package.content_hash()
    return package


def approve_review(package, expected_hash, expected_version, actor):
    if (
        actor != "manual"
        or package.version != expected_version
        or package.content_hash() != expected_hash
        or package.package_hash != expected_hash
    ):
        raise ValueError("review_approval_binding_mismatch")
    return {"reviewed_hash": expected_hash, "scope": "review_only", "submission_authorized": False}


def persist_review(session, listings, report, now):
    url = session.get_bind().url
    if (
        url.database not in {"careerpilot_discovery_review", "careerpilot_test"}
        or url.host not in {"127.0.0.1", "localhost"}
        or url.get_backend_name() != "postgresql"
    ):
        raise ValueError("isolated_discovery_database_required")
    key = digest({"listings": [j.model_dump(mode="json") for j in listings], "report": report})
    run_id = str(uuid5(NAMESPACE_URL, "discovery-review:" + key))
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": run_id})
    previous = session.get(DiscoveryRun, run_id)
    if previous:
        return {"run_id": run_id, "inserted": 0, "replay": True}
    inserted = 0
    for j in listings:
        values = {
            "source": j.source,
            "board": j.board,
            "external_id": j.external_id,
            "company": j.company,
            "title": j.title,
            "description": j.requirements.description,
            "location": j.location,
            "work_mode": j.requirements.work_mode,
            "application_url": canonical_url(j.application_url),
            "is_fixture": False,
            "discovered_at": j.observed_at,
            "last_seen_at": j.observed_at,
        }
        row = session.scalar(
            insert(Job)
            .values(**values)
            .on_conflict_do_nothing(constraint="uq_job_identity")
            .returning(Job.id)
        )
        inserted += row is not None
        if row is None:
            old = session.scalar(
                select(Job).where(
                    Job.source == j.source,
                    Job.board == j.board,
                    Job.external_id == j.external_id,
                    Job.is_fixture.is_(False),
                )
            )
            for field, value in values.items():
                if field != "discovered_at":
                    setattr(old, field, value)
    session.add(
        DiscoveryRun(
            id=run_id,
            source_id="isolated-real-discovery",
            mode="review_only",
            status="succeeded",
            started_at=now,
            finished_at=now,
            counts=report,
        )
    )
    session.flush()
    return {"run_id": run_id, "inserted": inserted, "replay": False}
