from copy import deepcopy

from app.integrations.approved_import import UNRESOLVED, approved_overlay
from app.integrations.controlled_import import ImportReview
from test_controlled_import import staged  # noqa: F401


def test_approval_preserves_original_blocks_unresolved_and_grants_no_authority(staged):  # noqa: F811
    data, _, _ = staged
    data["bundles"][0]["answers"] = [
        {
            "question": "Current CGPA?",
            "category": "fact",
            "answer": {
                "value": "synthetic-value",
                "status": "verified",
                "evidence": data["bundles"][0]["campaign_evidence"],
            },
        }
    ]
    review = ImportReview.model_validate(data)
    original = deepcopy(review.model_dump())
    overlay = approved_overlay(review)
    assert review.model_dump() == original
    assert overlay["bundles"][0]["answers"][0]["answer"]["value"] is None
    assert overlay["bundles"][0]["answers"][0]["answer"]["status"] == "unknown"
    assert overlay["unresolved"] == list(UNRESOLVED)
    assert not overlay["external_application_or_communication_allowed"]
    assert not overlay["policies_executable"] and not overlay["resume_assets_verified"]
