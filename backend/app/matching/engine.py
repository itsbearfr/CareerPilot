from datetime import UTC, datetime

from app.matching.schemas import Check, MatchRequest, MatchResult


def match(request: MatchRequest) -> MatchResult:
    c, policy, j = request.candidate, request.campaign, request.job
    checks = []

    def check(name, value, expected=True, reason="Requirement comparison"):
        outcome = "unknown" if value is None else ("pass" if value == expected else "fail")
        checks.append(Check(name=name, outcome=outcome, reason=reason))

    def stated(name, value):
        # Explicit human review plus an exact source quote are needed to use a job fact.
        return value if j.requirements_reviewed and name in j.evidence else None

    check(
        "reviewed_requirements",
        j.requirements_reviewed or None,
        reason="Job constraints require human source review",
    )
    check(
        "not_duplicate",
        None if request.duplicate_known is None else not request.duplicate_known,
        reason="Duplicate history must be checked; Phase 2 never submits",
    )
    if j.unresolved_requirements:
        check(
            "additional_requirements", None, reason="Role-specific requirements await confirmation"
        )
    check("internship", stated("is_internship", j.is_internship))
    check("open", stated("is_open", j.is_open))
    if j.deadline:
        check("deadline", stated("deadline", request.as_of <= j.deadline))
    domain = stated("domain", j.domain)
    check(
        "domain",
        None if domain is None else domain.casefold() in {d.casefold() for d in policy.domains},
    )
    if policy.paid_only:
        check("paid", stated("paid", j.paid))
    if j.graduation_years is not None:
        year = c.graduation_year.known()
        check(
            "graduation",
            stated("graduation_years", None if year is None else year in j.graduation_years),
        )
    if j.degrees is not None:
        degree = c.degree.known()
        check(
            "degree",
            stated(
                "degrees",
                None if degree is None else degree.casefold() in {d.casefold() for d in j.degrees},
            ),
        )
    mode = stated("work_mode", j.work_mode)
    if mode == "remote":
        country = c.residence_country.known()
        allowed = stated("remote_countries", j.remote_countries)
        worldwide = stated("remote_worldwide", j.remote_worldwide)
        fits = (
            True
            if worldwide is True
            else (
                None
                if allowed is None or country is None
                else country.casefold() in {s.casefold() for s in allowed}
            )
        )
        check("remote_country", fits, reason="Remote alone does not establish country eligibility")
    elif mode in {"onsite", "hybrid"}:
        allowed = c.onsite_countries.known()
        check(
            "onsite_country",
            stated(
                "work_country",
                None
                if allowed is None or j.work_country is None
                else j.work_country.casefold() in {s.casefold() for s in allowed},
            ),
        )
    else:
        check("work_mode", None)
    auth = stated("requires_existing_work_authorization", j.requires_existing_work_authorization)
    if auth is None:
        check("work_authorization", None)
    elif auth:
        countries = c.authorized_countries.known()
        check(
            "work_authorization",
            stated(
                "work_country",
                None
                if countries is None or j.work_country is None
                else j.work_country.casefold() in {s.casefold() for s in countries},
            ),
        )
    availability = c.availability.get(policy.track)
    if availability is None:
        check("availability", None)
    else:
        if j.start is None or (j.end is None and j.duration_months is None):
            check("availability_dates", None, reason="Start and end or duration must be verified")
        if j.hours_per_week is None and j.hours_per_day is None:
            check("availability_hours", None, reason="Working hours must be verified")
        for field, op in [
            ("start", lambda a, b: a <= b),
            ("end", lambda a, b: a >= b),
            ("hours_per_week", lambda a, b: a >= b),
            ("hours_per_day", lambda a, b: a >= b),
            ("duration_months", lambda a, b: a >= b),
        ]:
            required = getattr(j, field)
            if required is not None:
                candidate_field = "max_" + field if field.startswith("hours_") else field
                available = getattr(availability, candidate_field).known()
                check(field, stated(field, None if available is None else op(available, required)))
    skills = c.skills.known()
    known_skills = {s.casefold() for s in skills or []}
    missing = [s for s in j.mandatory_skills if s.casefold() not in known_skills]
    if j.mandatory_skills:
        # An absent skill is not proof of inability; request verification.
        check(
            "mandatory_skills",
            stated("mandatory_skills", True if skills is not None and not missing else None),
            reason="Unverified skill is unknown, not fabricated",
        )
    outcomes = {c.outcome for c in checks}
    status = (
        "ineligible" if "fail" in outcomes else "uncertain" if "unknown" in outcomes else "eligible"
    )
    breakdown = {}
    if status == "eligible":
        preferred = stated("preferred_skills", j.preferred_skills) or []
        target = {s.casefold() for s in j.mandatory_skills + preferred}
        # A transparent baseline, not semantic similarity or an LLM quality claim.
        alignment = len(target & known_skills) / len(target) if target else 0
        breakdown = {
            "skills": round(policy.weights["skills"] * alignment),
            "domain": policy.weights["domain"],
            "education": policy.weights["education"] if j.degrees or j.graduation_years else 0,
            "availability": policy.weights["availability"]
            if any(
                getattr(j, f) is not None
                for f in ("start", "end", "hours_per_week", "hours_per_day", "duration_months")
            )
            else 0,
            "growth": policy.weights["growth"] if j.growth_evidence else 0,
        }
    score = sum(breakdown.values()) if breakdown else None
    action = (
        "skip"
        if status == "ineligible" or (score is not None and score < 50)
        else ("prepare_for_review" if status == "eligible" and score >= 65 else "review")
    )
    return MatchResult(
        eligibility=status,
        checks=checks,
        score=score,
        score_breakdown=breakdown,
        missing_skills=missing,
        next_action=action,
        evaluated_at=datetime.now(UTC),
    )
