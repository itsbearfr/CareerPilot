"""Offline review envelope; deliberately has no workflow activation or provider access."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field

from app.integrations.google_readonly import ROLES
from app.matching.inputs import PrivateBundle, validate_sources
from app.matching.schemas import Evidence, StrictModel


class ImportFinding(StrictModel):
    code: str
    kind: Literal["missing", "conflict", "unsupported", "confirmation", "authorization"]
    description: str
    evidence: list[Evidence] = Field(default_factory=list)


class PreservedPolicy(StrictModel):
    key: str
    interpretation: str
    evidence: list[Evidence] = Field(min_length=1)
    runtime_enabled: Literal[False] = False


class ImportReview(StrictModel):
    schema_version: Literal[1] = 1
    status: Literal["pending_user_review"] = "pending_user_review"
    live_use_authorized: Literal[False] = False
    bundles: list[PrivateBundle] = Field(min_length=1)
    policies: list[PreservedPolicy] = Field(default_factory=list)
    findings: list[ImportFinding] = Field(default_factory=list)
    # Record schema defaults separately so they cannot masquerade as source facts.
    implementation_defaults: dict[str, str] = Field(default_factory=dict)


def validate_review(review: ImportReview, snapshots: dict, allowed_ids: set[str], now=None):
    now = now or datetime.now(UTC)
    if set(snapshots) != set(ROLES):
        raise ValueError("Exactly three approved document roles required")
    campaign_ids = [b.campaign.campaign_id for b in review.bundles]
    if len(set(campaign_ids)) != len(campaign_ids):
        raise ValueError("Duplicate campaign interpretation")
    for bundle in review.bundles:
        validate_sources(bundle, snapshots, allowed_ids, now)
    indexed = {s["document_id"]: s for s in snapshots.values()}
    for record in [*review.policies, *review.findings]:
        for evidence in record.evidence:
            source = indexed.get(evidence.document_id)
            if (
                source is None
                or evidence.snapshot_sha256 != source["sha256"]
                or evidence.quote not in source["text"]
            ):
                raise ValueError("Review evidence does not match approved snapshot")
    return {
        "status": review.status,
        "live_use_authorized": False,
        "validated_at_utc": now.isoformat(),
        "document_count": len(snapshots),
        "campaign_count": len(review.bundles),
        "answer_count_per_campaign": [len(b.answers) for b in review.bundles],
        "finding_count": len(review.findings),
        "policy_count": len(review.policies),
    }
