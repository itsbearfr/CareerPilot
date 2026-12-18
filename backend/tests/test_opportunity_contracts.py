"""Frozen Phase 0 outputs captured before Phase 1 extraction, using fictional records."""

import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import pytest
from app.assistant.intents import opportunity_answer
from app.browser.routing import route
from app.dashboard.product import jobs

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = json.loads((FIXTURES / "phase1_catalog.json").read_text("utf-8"))
LEGACY = json.loads((FIXTURES / "phase1_legacy.json").read_text("utf-8"))


@pytest.fixture
def opportunity_fixture(monkeypatch):
    fixture = deepcopy(FIXTURE)

    def lookup(job):
        return deepcopy(
            next((r for r in fixture["routes"] if r["url"] == job["application_url"]), route())
        )

    monkeypatch.setattr("app.browser.routing.for_job", lookup)
    return fixture


def test_entire_legacy_projection_and_input_are_preserved(opportunity_fixture):
    catalog = opportunity_fixture["catalog"]
    before = deepcopy(catalog)
    assert jobs(catalog) == LEGACY["product"]
    assert catalog == before


@pytest.mark.parametrize("question", list(LEGACY["chat"]))
def test_entire_legacy_chat_envelope_and_order(opportunity_fixture, question):
    assert (
        opportunity_answer(
            opportunity_fixture["catalog"],
            question,
            now=datetime.fromisoformat(opportunity_fixture["now"]),
        )
        == LEGACY["chat"][question]
    )


def test_empty_legacy_chat_has_no_action_authority():
    result = opportunity_answer([], "Find Python internships")
    assert result["opportunities"] == []
    assert result["mode"] == "catalog_query"
    assert result["live_portal_inspected"] is False
    assert "don’t have" in result["text"]


def test_legacy_explicit_null_observation_is_an_existing_error(opportunity_fixture):
    # Preserve/document this malformed-input limitation; fixing it is a separate change.
    row = {**opportunity_fixture["catalog"][0], "observed_at": None}
    with pytest.raises(AttributeError):
        opportunity_answer([row], "Find internships")


@pytest.mark.parametrize("case", LEGACY["queries"], ids=lambda c: c["name"])
def test_shared_query_matches_captured_javascript_filters(opportunity_fixture, case):
    from app.opportunities.schemas import OpportunityQuery, SavedState
    from app.opportunities.service import OpportunityService

    catalog = opportunity_fixture["catalog"]
    before = deepcopy(catalog)
    result = OpportunityService(lambda: catalog).query(
        OpportunityQuery.model_validate(case["query"]),
        SavedState.from_data(opportunity_fixture["state"]),
    )
    assert [j["external_id"] for j in result.items] == case["external_ids"]
    assert result.total == len(case["external_ids"])
    assert all(
        not p["application_policy"]["submission_authorized"]
        for j in result.items
        for p in j.get("matching", [])
    )
    assert catalog == before


@pytest.mark.parametrize("track", ["summer_2027", "six_month_remote"])
def test_campaign_exact_row_and_evidence_hash_parity(opportunity_fixture, track):
    from app.opportunities.service import campaign_opportunities

    actual = campaign_opportunities(opportunity_fixture["catalog"], track)
    assert actual == LEGACY["campaign"][track]
