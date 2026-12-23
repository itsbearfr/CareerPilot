"""Application policy v2: uncertainty is not incompatibility or execution authority."""

from copy import deepcopy

POLICY = "application_policy_v2"
PROCESS = {"human_requirement_review", "live_application_history_unchecked"}


def assess(categories, *, score=0, unknowns=(), form_blockers=(), confirmed_compatible=False):
    conflicts = sorted(
        set(
            categories.get("explicit_hard_failures", [])
            + categories.get("temporary_availability_mismatches", [])
        )
    )
    gaps = sorted(
        set(
            list(unknowns)
            + categories.get("missing_employer_information", [])
            + categories.get("unconfirmed_candidate_information", [])
        )
        - PROCESS
    )
    eligibility = (
        "ineligible"
        if conflicts
        else "eligible"
        if confirmed_compatible and not gaps
        else "potentially_eligible"
    )
    execution = sorted(
        set(list(form_blockers) + categories.get("application_history_conflicts", []))
    )
    return {
        "policy_version": POLICY,
        "eligibility": eligibility,
        "confidence": "confirmed" if eligibility == "eligible" else "incomplete_evidence",
        "hard_conflicts": conflicts,
        "information_gaps": gaps,
        "score": score,
        "preparation_permitted": not conflicts,
        "eligibility_allows_authorized_submission": not conflicts,
        "execution_blockers": execution,
        "execution_ready": False,
        "submission_authorized": False,
        "explanation": "An explicit requirement conflicts with verified facts"
        if conflicts
        else "Apply with truthful facts; unspecified employer terms are not disqualifying",
    }


def catalog_policy(catalog, *, read_only=False):
    """Only the Aurora read projection borrows untouched, nested input fields."""
    if read_only:
        result = [j.copy() for j in catalog]
        for j in result:
            if "matching" in j:
                j["matching"] = [m.copy() for m in j["matching"]]
    else:
        result = deepcopy(catalog)
    for job in result:
        for match in job.get("matching", []):
            match["application_policy"] = assess(
                match.get("categories", {}), score=match.get("alignment_score", 0)
            )
        if job.get("matching"):
            best = max(
                job["matching"],
                key=lambda m: (
                    m["application_policy"]["preparation_permitted"],
                    m.get("alignment_score", 0),
                ),
            )
            job["eligibility"] = best["application_policy"]["eligibility"]
    return result


def evaluate_application(listing, bundle, as_of):
    from app.matching.investigation import investigate

    review = investigate(listing, bundle, as_of)
    return assess(review["categories"], score=review["alignment_score"])
