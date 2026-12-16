"""Offline investigation plans. No contact lookup, dispatch or approval capability."""

from app.matching.discovery_review import evaluate

TEMPORARY = {
    "past_season",
    "winter_not_summer",
    "deadline_passed",
    "closed",
    "start_before_available",
    "end_exceeds_availability",
    "hours_per_week_exceeds_availability",
    "hours_per_day_exceeds_availability",
    "duration_months_exceeds_availability",
    "six_month_duration_mismatch",
    "six_month_campaign_requires_remote",
}
CANDIDATE = {
    "candidate_exact_dates",
    "candidate_weekly_hours",
    "onsite_or_relocation_confirmation",
    "graduation_year",
    "mandatory_skills_need_confirmation",
    "work_authorization_and_sponsorship_unconfirmed",
}
PROCESS = {"human_requirement_review", "live_application_history_unchecked"}
QUESTIONS = {
    "stipend_unconfirmed": "Is this a paid internship, and what is the stipend?",
    "employer_exact_dates": "What are the required start and end dates, and are they flexible?",
    "summer_2027_intake_unconfirmed": "Will this role accept Summer 2027 interns?",
    "six_month_duration_unconfirmed": "Is a six-month internship available?",
    "employer_hours": "What weekly hours and timezone overlap are required?",
    "remote_exception_requires_employer_confirmation": (
        "Can this role be performed remotely from India?"
    ),
    "remote_country_unconfirmed": "Are interns working from India eligible for this remote role?",
}


def investigate(
    listing,
    bundle,
    as_of,
    *,
    no_foreign_authorization=False,
    resume_verified=False,
    history="unchecked",
):
    if history not in {"unchecked", "clear", "conflict"}:
        raise ValueError("invalid_history_assessment")
    decision = evaluate(listing, bundle, as_of)
    hard = set(decision["hard_failures"])
    unknown = set(decision["unknowns"])
    job = listing.requirements
    # Absence of permission is now an explicit candidate fact, but only a stated
    # employer requirement may turn it into a confirmed hard conflict.
    if (
        no_foreign_authorization
        and job.requires_existing_work_authorization is True
        and job.work_country
        and job.work_country != "India"
    ):
        hard.add("required_foreign_work_authorization_absent")
        unknown.discard("work_authorization_and_sponsorship_unconfirmed")
    if history != "unchecked":
        unknown.discard("live_application_history_unchecked")
    categories = {
        "explicit_hard_failures": sorted(hard - TEMPORARY),
        "temporary_availability_mismatches": sorted(hard & TEMPORARY),
        "missing_employer_information": sorted(unknown - CANDIDATE - PROCESS),
        "unconfirmed_candidate_information": sorted(unknown & CANDIDATE),
        "missing_application_assets": ["verified_matching_resume_missing"]
        if resume_verified is False
        else [],
        "application_history_conflicts": ["known_application_conflict"]
        if history == "conflict"
        else [],
        "history_clearance_pending": history == "unchecked",
        "process_gates": sorted(unknown & PROCESS),
    }
    technical_fit = (
        decision["score_breakdown"]["skills"] >= 15 and decision["score_breakdown"]["domain"] > 0
    )
    eligible_to_investigate = (
        technical_fit and not categories["explicit_hard_failures"] and history != "conflict"
    )
    questions = [QUESTIONS[k] for k in sorted(unknown) if k in QUESTIONS]
    if technical_fit and "hours_per_week_exceeds_availability" in hard:
        questions.append(
            "Does the employer offer a separate part-time arrangement? "
            "The current hours do not fit."
        )
    if technical_fit and "end_exceeds_availability" in hard:
        questions.append(
            "Can the employer offer a shorter summer term? "
            "The published end exceeds confirmed availability."
        )
    if categories["explicit_hard_failures"] or history == "conflict":
        route = "exclude_current_terms"
    elif eligible_to_investigate and questions:
        route = "investigate_then_prepare_inquiry"
    elif hard:
        route = "revisit_if_terms_change"
    elif eligible_to_investigate:
        route = "candidate_and_history_review"
    else:
        route = "low_alignment_review"
    india = (
        job.work_country == "India"
        or job.work_mode == "remote"
        and (job.remote_worldwide or "India" in (job.remote_countries or []))
    )
    return {
        "asset_status": "verified"
        if resume_verified is True
        else "missing_verified_asset"
        if resume_verified is False
        else "not_assessed_for_unprepared_listing",
        "eligibility": "ineligible_current_terms" if hard else "uncertain",
        "categories": categories,
        "alignment_score": decision["advisory_score"],
        "technical_fit": technical_fit,
        "geographic_priority": "india_or_india_remote" if india else "foreign_or_unknown",
        "route": route,
        "investigation": {
            "steps": [
                "Recheck official role evidence",
                "Resolve listed employer questions",
                "Reconcile application history",
            ],
            "questions": questions,
        },
        "recruiter_inquiry": {
            "status": "offline_plan_only"
            if eligible_to_investigate and questions
            else "not_proposed",
            "recipient": None,
            "requires": [
                "verified_professional_contact",
                "exact_content_approval",
                "separate_sending_authorization",
                "shared_budget_and_opt_out_check",
            ],
            "questions": questions if eligible_to_investigate else [],
        },
        "submission_authorized": False,
        "sending_authorized": False,
    }


def investigation_rank(result):
    """Geography and actionable investigation precede raw score, without granting eligibility."""
    return (
        result["route"] != "exclude_current_terms",
        result["geographic_priority"] == "india_or_india_remote",
        result["technical_fit"],
        result["alignment_score"],
    )
