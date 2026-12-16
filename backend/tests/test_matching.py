import copy
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.matching.engine import match
from app.matching.evaluation import evaluate, load_cases
from app.matching.providers import assisted_match, minimized_payload
from app.matching.schemas import ApprovedAnswer, Campaign, Fact, MatchRequest
from fastapi.testclient import TestClient
from pydantic import ValidationError

DATA = Path(__file__).resolve().parents[2] / "evaluation/phase2_cases.json"
CASES = list(load_cases(DATA))


@pytest.mark.parametrize("case,match_request", CASES, ids=[c["id"] for c, _ in CASES])
def test_labeled_policy_cases(case, match_request):
    result = match(match_request)
    assert result.eligibility == case["expected"]
    assert result.mode == "read_only" and result.submission_owner == "bear"
    if case["expected"] != "eligible":
        assert result.score is None
    assert result.next_action in {"review", "skip", "prepare_for_review"}


def test_no_model_call_can_override_a_hard_failure():
    provider = MagicMock()
    request = next(r for c, r in CASES if c["id"] == "unpaid")
    assert assisted_match(request, provider).eligibility == "ineligible"
    provider.assess.assert_not_called()


def test_role_specific_unresolved_requirements_block_eligibility():
    request = CASES[0][1].model_copy(deep=True)
    request.job.unresolved_requirements = ["University approval not confirmed"]
    assert match(request).eligibility == "uncertain"


@pytest.mark.parametrize(
    "change",
    [
        {"evidence": ["Invented quote"]},
        {"relevant_projects": ["Invented candidate project"]},
        {"recommended_next_action": "submit"},
        {"technical_alignment": 101},
    ],
)
def test_model_output_validation_blocks_unsafe_advice(change):
    request = CASES[0][1]
    assessment = {
        "eligibility": "eligible",
        "technical_alignment": 100,
        "relevant_projects": [],
        "missing_qualifications": [],
        "mandatory_requirements": [],
        "preferred_requirements": [],
        "evidence": ["Mentoring and code reviews."],
        "recommended_next_action": "prepare_for_review",
        **change,
    }
    provider = MagicMock()
    provider.assess.return_value = assessment
    result = assisted_match(request, provider)
    assert result.model_error == "model_output_rejected"
    assert result.next_action == "review"
    assert result.score == match(request).score


def test_minimized_model_payload_omits_candidate_identity_and_provenance():
    payload = minimized_payload(CASES[0][1])
    assert set(payload) == {
        "candidate_skills",
        "job_description",
        "mandatory_skills",
        "preferred_skills",
        "allowed_actions",
    }
    assert "document_id" not in str(payload)
    assert "synthetic-candidate" not in str(payload)


def test_valid_advisory_model_cannot_raise_deterministic_score():
    request = next(r for c, r in CASES if c["id"] == "preferred_skill_missing")
    provider = MagicMock()
    provider.assess.return_value = {
        "eligibility": "eligible",
        "technical_alignment": 100,
        "relevant_projects": [],
        "missing_qualifications": [],
        "mandatory_requirements": [],
        "preferred_requirements": [],
        "evidence": ["Mentoring and code reviews."],
        "recommended_next_action": "prepare_for_review",
    }
    result = assisted_match(request, provider)
    assert result.model_error is None
    assert result.advisory_model.technical_alignment == 100
    assert result.score == match(request).score < 100


def test_unknown_and_conflicted_facts_cannot_have_actionable_values():
    for status in ("unknown", "conflicted", "verified"):
        with pytest.raises(ValidationError):
            Fact[str](value="unsupported", status=status)
    with pytest.raises(ValidationError):
        ApprovedAnswer(
            question="I certify",
            category="personal_confirmation",
            answer=CASES[0][1].candidate.degree,
        )


def test_owner_mode_weights_and_timezone_constraints():
    base = {"campaign_id": "demo", "track": "summer", "domains": ["Software Engineering"]}
    for changes in (
        {"submission_owner": "careerpilot"},
        {"mode": "live"},
        {"timezone": "not-a-zone"},
        {"weights": {"skills": 100}},
    ):
        with pytest.raises(ValidationError):
            Campaign(**base, **changes)


def test_evidence_must_match_listing():
    data = copy.deepcopy(CASES[0][1].model_dump())
    data["job"]["evidence"]["paid"] = "invented evidence"
    with pytest.raises(ValidationError):
        MatchRequest.model_validate(data)


def test_preview_is_authenticated_stateless_and_does_not_echo_invalid_pii(settings):
    engine = MagicMock()
    with TestClient(create_app(settings, engine=engine)) as client:
        payload = CASES[0][1].model_dump(mode="json")
        assert client.post("/matching/preview", json=payload).status_code == 401
        headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
        result = client.post("/matching/preview", json=payload, headers=headers)
        assert result.status_code == 200
        assert result.json()["eligibility"] == "eligible"
        payload["candidate"]["unexpected"] = "private@example.invalid"
        result = client.post("/matching/preview", json=payload, headers=headers)
        assert result.status_code == 422
        assert "private@example.invalid" not in result.text
    engine.connect.assert_not_called()


def test_evaluation_reports_all_labels():
    report = evaluate(DATA)
    assert report["cases"] == 20
    assert report["accuracy"] == 1
    assert report["eligible_precision"] == report["eligible_recall"] == 1
    assert set(report["confusion_matrix"]) == {"eligible", "ineligible", "uncertain"}
