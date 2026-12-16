import pytest
from app.matching.investigation import investigate, investigation_rank
from test_discovery_review import sample


def test_missing_employer_facts_have_inquiry_route_not_hard_failure():
    listing, bundle, now = sample(paid=None, hours_per_week=None)
    result = investigate(listing, bundle, now.date())
    assert result["eligibility"] == "uncertain"
    assert result["route"] == "investigate_then_prepare_inquiry"
    assert "stipend_unconfirmed" in result["categories"]["missing_employer_information"]
    assert result["categories"]["application_history_conflicts"] == []
    assert result["categories"]["history_clearance_pending"]
    assert result["recruiter_inquiry"]["recipient"] is None
    assert not result["sending_authorized"] and not result["submission_authorized"]


@pytest.mark.parametrize("required", [None, False, True])
def test_foreign_permission_never_inferred(required):
    listing, bundle, now = sample(
        work_country="United States", requires_existing_work_authorization=required
    )
    result = investigate(listing, bundle, now.date(), no_foreign_authorization=True)
    assert (
        "required_foreign_work_authorization_absent"
        in result["categories"]["explicit_hard_failures"]
    ) is (required is True)


def test_current_hours_conflict_remains_ineligible_but_can_investigate_changed_terms():
    listing, bundle, now = sample(hours_per_week=40)
    result = investigate(listing, bundle, now.date())
    assert result["eligibility"] == "ineligible_current_terms"
    assert (
        "hours_per_week_exceeds_availability"
        in result["categories"]["temporary_availability_mismatches"]
    )
    assert result["route"] == "investigate_then_prepare_inquiry"
    assert not result["submission_authorized"]


@pytest.mark.parametrize("history", ["clear", "unchecked", "conflict"])
def test_asset_and_history_independent_of_eligibility(history):
    listing, bundle, now = sample()
    r = investigate(listing, bundle, now.date(), history=history, resume_verified=False)
    assert r["categories"]["missing_application_assets"]
    assert bool(r["categories"]["application_history_conflicts"]) is (history == "conflict")
    assert r["categories"]["history_clearance_pending"] is (history == "unchecked")
    assert not r["submission_authorized"]


def test_india_investigation_precedes_higher_foreign_score():
    listing, bundle, now = sample()
    india = investigate(listing, bundle, now.date())
    foreign = {**india, "geographic_priority": "foreign_or_unknown", "alignment_score": 100}
    india["alignment_score"] = 70
    assert investigation_rank(india) > investigation_rank(foreign)


def test_explicit_unpaid_cannot_become_inquiry_or_authority():
    listing, bundle, now = sample(paid=False)
    r = investigate(listing, bundle, now.date())
    assert "unpaid" in r["categories"]["explicit_hard_failures"]
    assert r["route"] == "exclude_current_terms"
    assert r["recruiter_inquiry"]["status"] == "not_proposed"


def test_unassessed_asset_is_not_reported_as_confirmed_missing():
    listing, bundle, now = sample()
    r = investigate(listing, bundle, now.date(), resume_verified=None)
    assert r["asset_status"] == "not_assessed_for_unprepared_listing"
    assert r["categories"]["missing_application_assets"] == []
