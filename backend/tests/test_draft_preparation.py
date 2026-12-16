import hashlib

import pytest
from app.outreach.domain import CommunicationError
from app.outreach.draft_preparation import (
    DraftProposal,
    execute_external_action,
    package_hash,
    verify_attachment_bytes,
)
from pydantic import ValidationError


def proposal(**updates):
    return DraftProposal.model_validate(
        {
            "company": "Synthetic Company",
            "company_domain": "example.invalid",
            "recipient": "careers@example.invalid",
            "sender": "candidate@example.invalid",
            "contact_source_url": "https://example.invalid/contact",
            "contact_source_excerpt": "careers@example.invalid - careers",
            "researched_on": "2026-12-02",
            "opportunity_url": "https://example.invalid/intern",
            "opportunity_status": "summer_dates_unconfirmed",
            "subject": "Summer inquiry",
            "body": "Synthetic review text.",
            "attachment": {"family": "ai", "filename": "synthetic.pdf"},
            "candidate_facts": ["Synthetic verified fact"],
            "approved_import_sha256": "a" * 64,
            "limitations": ["No creation approval"],
            **updates,
        }
    )


@pytest.mark.parametrize(
    "change",
    [
        {"recipient": "guessed@example.invalid"},
        {"contact_source_url": "https://unrelated.invalid/contact"},
        {"opportunity_url": "http://example.invalid/intern"},
        {"recipient": "careers@example.invalid,other@example.invalid"},
        {"subject": "Hello\r\nBcc: other@example.invalid"},
        {"draft_creation_authorized": True},
        {"sending_authorized": True},
        {"cc": "other@example.invalid"},
    ],
)
def test_unverified_contact_header_injection_and_authority_escalation_rejected(change):
    with pytest.raises(ValidationError):
        proposal(**change)


@pytest.mark.parametrize(
    "field,value",
    [
        ("body", "Changed text"),
        ("subject", "Changed subject"),
        ("sender", "another@example.invalid"),
        ("candidate_facts", ["Different fact"]),
        ("attachment", {"family": "sde", "filename": "other.pdf"}),
    ],
)
def test_exact_package_hash_invalidated_by_material_changes(field, value):
    before = proposal()
    after = proposal(**{field: value})
    assert package_hash(before) != package_hash(after)
    assert package_hash(before) == package_hash(
        DraftProposal.model_validate_json(before.model_dump_json())
    )


@pytest.mark.parametrize(
    "action", ["drafts.create", "drafts.send", "messages.send", "batch", "schedule"]
)
def test_preparation_cannot_execute_any_external_action(action):
    with pytest.raises(CommunicationError, match="external_actions_disabled"):
        execute_external_action(action, approved=True)


def test_missing_and_changed_attachment_blocks_use():
    data = b"%PDF- synthetic integrity fixture only"
    with pytest.raises(CommunicationError):
        verify_attachment_bytes(proposal(), data)
    p = proposal(
        attachment={
            "family": "ai",
            "filename": "synthetic.pdf",
            "status": "verified",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        }
    )
    verify_attachment_bytes(p, data)
    with pytest.raises(CommunicationError):
        verify_attachment_bytes(p, data + b"changed")
    with pytest.raises(ValidationError):
        proposal(attachment={"family": "ai", "filename": "synthetic.pdf", "status": "verified"})
