import pytest
from app.matching.application_policy import assess, catalog_policy


@pytest.mark.parametrize(
    "unknown",
    [
        "summer_2027_intake_unconfirmed",
        "employer_exact_dates",
        "six_month_duration_unconfirmed",
        "employer_hours",
        "stipend_unconfirmed",
        "graduation_year",
        "cgpa_unknown",
        "work_mode_unconfirmed",
        "preferred_skills_unknown",
    ],
)
def test_unspecified_terms_do_not_prevent_preparation(unknown):
    p = assess({"missing_employer_information": [unknown]}, score=0)
    assert p["eligibility"] == "potentially_eligible"
    assert p["preparation_permitted"] and p["eligibility_allows_authorized_submission"]
    assert not p["execution_ready"] and not p["submission_authorized"]


@pytest.mark.parametrize(
    "conflict",
    [
        "unpaid",
        "candidate_fee",
        "closed",
        "advanced_degree_required",
        "graduation_year_mismatch",
        "required_foreign_work_authorization_absent",
    ],
)
def test_explicit_conflict_still_blocks(conflict):
    p = assess({"explicit_hard_failures": [conflict]}, score=100)
    assert p["eligibility"] == "ineligible" and not p["preparation_permitted"]


def test_confirmed_fit_is_independent_from_execution():
    p = assess({}, confirmed_compatible=True, form_blockers=["consent", "captcha"])
    assert p["eligibility"] == "eligible"
    assert p["execution_blockers"] == ["captcha", "consent"]
    assert not p["submission_authorized"]


def test_catalog_revaluation_does_not_mutate_original_evidence():
    rows = [{"matching": [{"alignment_score": 80, "categories": {}}], "eligibility": "uncertain"}]
    updated = catalog_policy(rows)
    assert rows[0]["eligibility"] == "uncertain"
    assert updated[0]["eligibility"] == "potentially_eligible"


def test_pilot_v2_unknown_employer_terms_do_not_override_personal_or_history_gates():
    from app.pilot.handoff import Package
    from test_first_application_pilot import Pilot

    raw = Pilot(None).package
    raw["eligibility_policy"] = "application_policy_v2"
    for check in raw["checks"].values():
        check["status"] = "unknown"
    p = Package.model_validate(raw)
    assert set(p.blockers()) == {"history", "privacy_consent"}
    raw["checks"]["paid"]["status"] = "fail"
    raw["answers"][0]["confirmed"] = False
    p = Package.model_validate(raw)
    assert {"paid", "answer:name"}.issubset(p.blockers())
    raw["eligibility_policy"] = "strict_v1"
    assert "weekly_hours" in Package.model_validate(raw).blockers()
