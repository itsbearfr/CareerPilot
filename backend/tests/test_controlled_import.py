import hashlib
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.integrations.controlled_import import ImportReview, validate_review
from app.integrations.google_readonly import INTEGRATION_SERVICE, ROLES
from pydantic import ValidationError


@pytest.fixture
def staged():
    now = datetime.now(UTC)
    text = "Synthetic approved source; no sending authority."
    digest = hashlib.sha256(text.encode()).hexdigest()
    snapshots = {
        role: {
            "document_id": role + "_synthetic",
            "text": text,
            "sha256": digest,
            "access": "careerpilot_independent_oauth",
            "retrieved_at": now.isoformat(),
        }
        for role in ROLES
    }
    evidence = {
        "document_id": snapshots[ROLES[0]]["document_id"],
        "snapshot_sha256": digest,
        "quote": text,
    }
    review = {
        "bundles": [
            {
                "candidate": {"candidate_ref": "synthetic"},
                "campaign": {"campaign_id": "synthetic", "track": "summer", "domains": ["AI"]},
                "campaign_evidence": [evidence],
            }
        ],
        "policies": [{"key": "source_policy", "interpretation": text, "evidence": [evidence]}],
        "findings": [
            {
                "code": "unapproved",
                "kind": "authorization",
                "description": "No workflow authority.",
                "evidence": [evidence],
            }
        ],
    }
    return review, snapshots, now


def test_review_validates_without_activating_and_keeps_unknowns(staged):
    data, snapshots, now = staged
    review = ImportReview.model_validate(data)
    result = validate_review(review, snapshots, {s["document_id"] for s in snapshots.values()}, now)
    assert result["status"] == "pending_user_review"
    assert result["live_use_authorized"] is False
    assert review.bundles[0].candidate.full_name.known() is None
    assert review.policies[0].runtime_enabled is False


@pytest.mark.parametrize("mutation", ["approved", "live", "policy_enabled", "extra"])
def test_review_cannot_become_a_live_permission(staged, mutation):
    data, _, _ = staged
    if mutation == "approved":
        data["status"] = "approved"
    if mutation == "live":
        data["live_use_authorized"] = True
    if mutation == "policy_enabled":
        data["policies"][0]["runtime_enabled"] = True
    if mutation == "extra":
        data["send_email"] = True
    with pytest.raises(ValidationError):
        ImportReview.model_validate(data)


@pytest.mark.parametrize(
    "mutation", ["role", "stale", "digest", "policy_quote", "finding_quote", "duplicate_campaign"]
)
def test_review_rejects_invalid_provenance_and_duplicate_campaign(staged, mutation):
    data, snapshots, now = staged
    ids = {s["document_id"] for s in snapshots.values()}
    review = ImportReview.model_validate(data)
    if mutation == "role":
        snapshots["unexpected"] = snapshots.pop(ROLES[0])
    if mutation == "stale":
        snapshots[ROLES[0]]["retrieved_at"] = (now - timedelta(days=2)).isoformat()
    if mutation == "digest":
        snapshots[ROLES[0]]["text"] = "changed"
    if mutation == "policy_quote":
        review.policies[0].evidence[0].quote = "invented"
    if mutation == "finding_quote":
        review.findings[0].evidence[0].quote = "invented"
    if mutation == "duplicate_campaign":
        review.bundles.append(review.bundles[0])
    with pytest.raises(ValueError):
        validate_review(review, snapshots, ids, now)


@pytest.fixture
def command(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "scripts/import_phase4_5.py"
    spec = importlib.util.spec_from_file_location("controlled_import_command", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    directory = tmp_path / "private/phase4_5"
    directory.mkdir(parents=True)
    now = datetime.now(UTC)
    manifest = {
        "operation": "one_controlled_three_doc_import",
        "authorized_at": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(minutes=5)).isoformat(),
        "resources": {r + "_file_id": r + "_synthetic" for r in ROLES},
    }
    loader = MagicMock(return_value=SimpleNamespace(token="synthetic"))
    reader = MagicMock(return_value={"synthetic": "private-body-not-for-logs"})
    monkeypatch.setattr(module, "load_credentials", loader)
    monkeypatch.setattr(module, "read_documents", reader)
    return module, directory, manifest, loader, reader


@pytest.mark.parametrize(
    "fault", ["expired", "future", "extra_role", "wrong_operation", "already_read"]
)
def test_import_gate_prevents_credential_access(command, fault):
    module, directory, manifest, loader, reader = command
    if fault == "expired":
        manifest["expires_at"] = "2000-01-01T00:00:00+00:00"
    if fault == "future":
        manifest["authorized_at"] = "2100-01-01T00:00:00+00:00"
    if fault == "extra_role":
        manifest["resources"]["tracker_file_id"] = "synthetic"
    if fault == "wrong_operation":
        manifest["operation"] = "send"
    if fault == "already_read":
        (directory / "snapshots.json").write_text("existing-private")
    (directory / "read_authorization.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        module.main()
    loader.assert_not_called()
    reader.assert_not_called()


def test_import_saves_private_batch_only_and_preserves_prior_batch(command, capsys):
    module, directory, manifest, loader, reader = command
    (directory / "read_authorization.json").write_text(json.dumps(manifest))
    module.main()
    assert loader.call_args.kwargs["vault_service"] == INTEGRATION_SERVICE
    assert reader.call_args.args[0] == manifest["resources"]
    assert "private-body-not-for-logs" not in capsys.readouterr().out
    original = (directory / "snapshots.json").read_bytes()
    with pytest.raises(ValueError):
        module.main()
    assert (directory / "snapshots.json").read_bytes() == original
    assert reader.call_count == 1


def test_failed_import_does_not_save_partial_batch(command):
    module, directory, manifest, _, reader = command
    (directory / "read_authorization.json").write_text(json.dumps(manifest))
    reader.side_effect = ValueError("synthetic failure")
    with pytest.raises(ValueError):
        module.main()
    assert not (directory / "snapshots.json").exists()
