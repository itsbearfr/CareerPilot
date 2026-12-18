"""Identity, read-only parity and dependency boundaries for shared opportunity services."""

import ast
import subprocess
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import pytest
from app.opportunities.identity import identify, resolve_reference
from app.opportunities.schemas import OpportunityQuery, SavedState
from app.opportunities.search import campaign_policy, fresh, matching_for, policy_for
from app.opportunities.service import OpportunityService, conversation_choices
from pydantic import ValidationError
from test_opportunity_contracts import FIXTURE, LEGACY, opportunity_fixture  # noqa: F401


@pytest.mark.parametrize(
    "changes,same",
    [
        ({}, True),
        ({"application_url": "https://baseline.invalid/jobs/python-1?utm_source=synthetic"}, True),
        ({"title": "Renamed Python Intern"}, True),
        ({"external_id": "another-vacancy"}, False),
        ({"source": "lever"}, False),
        ({"board": "another-board"}, False),
        ({"is_fixture": False}, False),
        ({"is_fixture": None}, False),
    ],
)
def test_provider_identity_preserves_vacancy_and_fixture_boundaries(changes, same):
    original = FIXTURE["catalog"][0]
    updated = {**original, **changes}
    assert (identify(original).canonical_id == identify(updated).canonical_id) is same
    assert identify(updated).application_url == updated["application_url"]


def test_missing_provider_ids_keep_exact_url_role_and_historical_aliases():
    original = {**FIXTURE["catalog"][0], "external_id": None, "id": 41}
    identity = identify(original)
    assert identity.database_id == 41 and "database:41" in identity.aliases
    assert identify({**original, "title": "AI Intern"}).canonical_id != identity.canonical_id
    assert (
        identify(
            {**original, "application_url": original["application_url"] + "?role=2"}
        ).canonical_id
        != identity.canonical_id
    )
    assert resolve_reference([original], identity.legacy_key) == [original]
    assert resolve_reference([original], identity.canonical_id) == [original]
    assert resolve_reference([original], "unknown") == []


def test_canonical_url_is_an_alias_not_automatic_merge():
    first = FIXTURE["catalog"][0]
    second = {
        **first,
        "source": "lever",
        "application_url": first["application_url"] + "?utm_source=demo",
    }
    assert identify(first).canonical_url == identify(second).canonical_url
    assert identify(first).canonical_id != identify(second).canonical_id
    assert resolve_reference([first, second], first["application_url"]) == [first, second]


def test_service_uses_injected_snapshot_clock_and_never_mutates_it(opportunity_fixture):  # noqa: F811
    calls = []
    rows = opportunity_fixture["catalog"]
    before = deepcopy(rows)
    service = OpportunityService(
        lambda: calls.append("read") or rows, clock=lambda: datetime.fromisoformat(FIXTURE["now"])
    )
    first = service.query(OpportunityQuery(view="chat", page_size=8))
    assert [j["application_url"] for j in first.items] == [
        j["application_url"] for j in LEGACY["chat"]["Find internships"]["opportunities"]
    ]
    first.items[0]["matching"][0]["application_policy"]["hard_conflicts"].append("test-mutation")
    assert rows == before and calls == ["read"]
    assert service.resolve(identify(rows[0]).legacy_key) == [
        LEGACY["product"][0],
        LEGACY["product"][-1],
    ]


def test_saved_hidden_restored_and_stable_page_order(opportunity_fixture):  # noqa: F811
    service = OpportunityService(lambda: opportunity_fixture["catalog"])
    state = SavedState.from_data(opportunity_fixture["state"])
    query = OpportunityQuery(view="product", scope="saved", min_score=0)
    saved = service.query(query, state)
    assert all(j["key"] in state.saved and j["key"] not in state.dismissed for j in saved.items)
    hidden = service.query(query.model_copy(update={"scope": "dismissed"}), state)
    restored = service.query(query.model_copy(update={"scope": "active"}), SavedState(state.saved))
    assert {j["key"] for j in hidden.items} <= {j["key"] for j in restored.items}
    all_rows = service.query(OpportunityQuery(view="product"))
    paged = service.query(OpportunityQuery(view="product", page_size=8, page=999))
    assert paged.page == paged.pages and paged.items == all_rows.items[(paged.page - 1) * 8 :]
    ties = [j["external_id"] for j in all_rows.items if j["company"] == "Tie Labs"]
    assert ties == ["tie-a", "tie-b"]


def test_admission_interpretation_never_authorizes_or_erases_blockers(opportunity_fixture):  # noqa: F811
    result = OpportunityService(lambda: opportunity_fixture["catalog"]).query(
        OpportunityQuery(view="campaign")
    )
    unknown = result.items[0]
    policy = policy_for(unknown, "summer_2027")
    admission = campaign_policy(matching_for(unknown, "summer_2027"))
    assert (
        policy["eligibility"] == "potentially_eligible" and admission["eligibility"] == "eligible"
    )
    assert not admission["submission_authorized"] and not admission["execution_ready"]
    conflict = next(j for j in result.items if j["external_id"] == "route-conflict")
    assert policy_for(conflict, "summer_2027")["preparation_permitted"] is False
    assert campaign_policy(matching_for(conflict, "summer_2027"))["eligibility"] == "ineligible"
    assert conflict["portal_route"]["submission_authorized"] is False


def test_fallback_retains_its_distinct_closed_and_non_https_contract(opportunity_fixture):  # noqa: F811
    rows = [r for r in opportunity_fixture["catalog"] if r["external_id"] in {"closed-4", "http"}]
    assert {j["external_id"] for j in conversation_choices(rows, "Python")} == {"closed-4", "http"}
    assert OpportunityService(lambda: rows).query(OpportunityQuery(view="chat")).items == []


@pytest.mark.parametrize(
    "observed,expected",
    [
        ("2026-12-16T10:00:00Z", True),
        ("2026-12-16T09:59:59Z", False),
        ("2026-12-17T15:30:00+05:30", True),
        ("2026-12-18T10:00:00Z", False),
        ("2026-12-17T10:00:00", False),
        ("invalid", False),
        ("", False),
    ],
)
def test_freshness_boundary_is_observation_not_publication(observed, expected):
    assert (
        fresh(
            {"observed_at": observed, "published_at": "1900-01-01"},
            datetime.fromisoformat(FIXTURE["now"]),
        )
        is expected
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {"submission_authorized": True},
        {"view": "send"},
        {"page": 0},
        {"page_size": 201},
        {"min_score": float("nan")},
    ],
)
def test_query_rejects_unsupported_commands_and_unbounded_inputs(invalid):
    with pytest.raises(ValidationError):
        OpportunityQuery.model_validate(invalid)


def test_domain_import_and_queries_need_no_ui_fastapi_or_running_services():
    code = """
import sys
from app.opportunities.service import OpportunityService
from app.opportunities.schemas import OpportunityQuery
assert OpportunityService(lambda: []).query(OpportunityQuery()).items == []
assert not any(n.startswith(('app.dashboard', 'fastapi', 'app.campaigns')) for n in sys.modules)
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    root = Path(__file__).parents[1] / "app/opportunities"
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(
                    ("app.dashboard", "fastapi", "app.campaigns")
                )


def test_browser_query_transport_keeps_newest_response_without_retry():
    subprocess.run(["node", "backend/tests/opportunity_query.cjs"], check=True)
