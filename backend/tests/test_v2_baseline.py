"""Phase 0 contracts across existing callers; no new product behavior or providers."""

import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.applications.fixtures import scenario
from app.assistant.intents import opportunity_answer
from app.dashboard.product import jobs
from app.integrations.gmail_sandbox import InboxMessage, decode_resource, gmail_resource
from app.main import create_app
from app.matching.engine import match
from app.matching.schemas import MatchRequest
from app.outreach.domain import sandbox_email
from fastapi.testclient import TestClient

FIXTURE = Path(__file__).parent / "fixtures/v2_baseline.json"


@pytest.fixture
def baseline():
    return json.loads(FIXTURE.read_text("utf-8"))


def test_product_and_chat_preserve_different_listing_contracts(baseline):
    original = deepcopy(baseline["catalog"])
    product = jobs(original)
    chat = opportunity_answer(
        original, baseline["query"], now=datetime.fromisoformat(baseline["now"])
    )
    expected = baseline["expected"]
    assert len(product) == expected["product_rows"]
    assert [j["eligibility"] for j in product] == expected["product_eligibility"]
    assert [j["application_url"] for j in chat["opportunities"]] == expected["chat_urls"]
    assert [j["freshness"] for j in chat["opportunities"]] == expected["chat_freshness"]
    assert not chat["live_portal_inspected"]
    assert original == baseline["catalog"]
    # The product projection retains closed/non-intern rows; chat applies its own filters.
    assert product[3]["closed"] and not product[4]["relevant"]
    assert all(
        not m["application_policy"]["submission_authorized"]
        for row in product
        for m in row["matching"]
    )


def test_provider_identity_and_legacy_product_key_are_distinct(baseline):
    first = baseline["catalog"][0]
    alias = {**deepcopy(first), "source": "lever", "external_id": "alias-1"}
    result = jobs([first, alias])
    assert len(result) == 2 and result[0]["key"] == result[1]["key"]
    assert result[0]["external_id"] != result[1]["external_id"]
    assert len(result[0]["key"]) == 64
    # The shared fixture also retains contact and provider message/thread identities.
    contact = baseline["contact"]
    assert sandbox_email(contact["email"]) == contact["email"] and not contact["verified"]
    message = InboxMessage.model_validate(baseline["inbox"][0])
    assert decode_resource(gmail_resource(message)) == baseline["inbox"][0]


def test_reviewed_matching_and_unknown_terms_keep_distinct_results(baseline):
    now = datetime.fromisoformat(baseline["now"])
    _, preparation = scenario(now)
    request = MatchRequest(
        candidate=preparation.bundle["candidate"],
        campaign=preparation.bundle["campaign"],
        job=preparation.job,
        duplicate_known=False,
        as_of=now.date(),
    )
    known = match(request)
    assert (known.eligibility, known.score, known.next_action) == (
        "eligible", 100, "prepare_for_review"
    )
    request.job.requirements_reviewed = False
    unknown = match(request)
    assert (unknown.eligibility, unknown.score, unknown.next_action) == (
        "uncertain", None, "review"
    )


def test_discovery_api_error_payloads_do_not_echo_inputs(settings, baseline):
    engine = MagicMock()
    expected = baseline["expected"]
    headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
    with TestClient(create_app(settings, engine=engine)) as client:
        assert client.get("/health").json() == expected["health"]
        response = client.get("/jobs")
        assert (response.status_code, response.json()) == (401, expected["auth_error"])
        response = client.post("/discovery", headers=headers, json={"source_id": "unknown"})
        assert (response.status_code, response.json()) == (404, expected["source_error"])
        response = client.post(
            "/discovery", headers=headers,
            json={"source_id": "demo-greenhouse", "private_sentinel": "SYNTHETIC_ONLY"},
        )
        assert (response.status_code, response.json()) == (422, expected["schema_error"])
    engine.connect.assert_not_called()


@pytest.mark.parametrize("ini", [
    "alembic.ini", "browser_alembic.ini", "outreach_alembic.ini", "pilot_alembic.ini"
])
def test_independent_migration_heads_are_preserved(baseline, ini):
    expected = baseline["expected"]["heads"][ini]
    assert ScriptDirectory.from_config(Config(ini)).get_heads() == [expected]
