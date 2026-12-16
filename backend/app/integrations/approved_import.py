"""Approval overlay. Never changes imported evidence or authorizes an external action."""

from app.applications.domain import digest
from app.integrations.controlled_import import ImportReview
from app.matching.inputs import PrivateBundle

UNRESOLVED = (
    "earthquake_project_stack",
    "transcript_dependent_cgpa",
    "exact_six_month_dates_and_hours",
    "resume_assets",
    "unsupported_or_ambiguous_policies",
)


def approved_overlay(review: ImportReview):
    bundles = []
    blocked = []
    for original in review.bundles:
        data = original.model_dump(mode="json")
        for answer in data["answers"]:
            question = answer["question"].lower()
            if any(term in question for term in ("cgpa", "gpa", "general availability")):
                answer["answer"] = {
                    "value": None,
                    "status": "unknown",
                    "evidence": answer["answer"]["evidence"],
                }
                blocked.append(answer["question"])
        # Existing conflicted projects/null dates remain unchanged; no résumé is inferred.
        bundles.append(PrivateBundle.model_validate(data).model_dump(mode="json"))
    return {
        "status": "interpretation_approved_with_exclusions",
        "live_use_authorized": False,
        "review_digest": digest(review.model_dump(mode="json")),
        "bundles": bundles,
        "unresolved": list(UNRESOLVED),
        "blocked_answer_questions": sorted(set(blocked)),
        "policies_executable": False,
        "resume_assets_verified": False,
        "external_application_or_communication_allowed": False,
        "note": "Original source/review and Bear permissions preserved; no authority transfer.",
    }
