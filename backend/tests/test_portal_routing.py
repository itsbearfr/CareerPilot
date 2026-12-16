import pytest
from app.browser.routing import for_job, route


@pytest.mark.parametrize(
    "facts,expected",
    [
        (
            {"uncertain": True, "supported": True, "verified": True, "evidence_current": True},
            "hold_uncertain",
        ),
        ({"restricted": True}, "manual_or_supported_route"),
        ({"unsupported": True}, "manual_or_supported_route"),
        ({"manual_gates": ["authentication"]}, "manual_assistance"),
        ({"manual_gates": ["assessment"]}, "manual_assistance"),
        ({"supported": True}, "verification_required"),
        ({"supported": True, "verified": True}, "verification_required"),
        ({"supported": True, "verified": True, "evidence_current": True}, "automated_preparation"),
        ({}, "verification_required"),
    ],
)
def test_route_does_not_grant_authority(facts, expected):
    r = route(**facts)
    assert r["route"] == expected and not r["submission_authorized"] and not r["automatic_retry"]
    assert r["retain_reservation"] == facts.get("uncertain", False)


def test_retained_portal_evidence_is_not_brand_compatibility():
    assert (
        for_job(
            {
                "application_url": "https://etherealsoftech.com/careers/apply/?role=internship-program&track=ai-ml"
            }
        )["route"]
        == "manual_or_supported_route"
    )
    assert (
        for_job({"application_url": "https://www.vestval.com/careers/ai-intern"})["route"]
        == "manual_or_supported_route"
    )


def test_new_hard_requirement_overlay_preserves_original_catalog():
    from copy import deepcopy

    from app.dashboard.product import jobs

    catalog = [
        {
            "company": "Rubrik",
            "title": "Software Engineer (UI) - Winter Intern",
            "application_url": "https://www.rubrik.com/company/careers/departments/job.8413157?gh_jid=8413157",
            "matching": [{"track": "summer_2027", "alignment_score": 25, "categories": {}}],
        }
    ]
    original = deepcopy(catalog)
    result = jobs(catalog)[0]
    policy = result["matching"][0]["application_policy"]
    assert policy["eligibility"] == "ineligible"
    assert not policy["preparation_permitted"]
    assert not policy["eligibility_allows_authorized_submission"]
    assert "graduation_year_mismatch" in policy["hard_conflicts"]
    assert catalog == original


def test_unverified_portal_does_not_make_candidate_ineligible():
    from app.dashboard.product import jobs

    row = jobs(
        [
            {
                "company": "Vestval",
                "title": "AI Intern",
                "application_url": "https://www.vestval.com/careers/ai-intern",
                "matching": [{"track": "summer_2027", "alignment_score": 70, "categories": {}}],
            }
        ]
    )[0]
    assert row["portal_route"]["route"] == "manual_or_supported_route"
    assert row["matching"][0]["application_policy"]["preparation_permitted"]
    assert (
        for_job({"application_url": "https://jobs.lever.co/unknown"})["route"]
        == "verification_required"
    )
