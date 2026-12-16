import hashlib
from datetime import UTC, datetime, timedelta

from pydantic import Field

from app.matching.schemas import ApprovedAnswer, Campaign, CandidateProfile, Evidence, StrictModel


class PrivateBundle(StrictModel):
    candidate: CandidateProfile
    campaign: Campaign
    answers: list[ApprovedAnswer] = Field(default_factory=list)
    campaign_evidence: list[Evidence] = Field(min_length=1)


def validate_sources(
    bundle: PrivateBundle,
    snapshots: dict,
    allowed_ids: set[str],
    now: datetime | None = None,
    max_age_hours: int = 24,
    access_kind: str = "careerpilot_independent_oauth",
):
    now = now or datetime.now(UTC)
    indexed = {}
    for snapshot in snapshots.values():
        doc_id = snapshot["document_id"]
        if doc_id in indexed:
            raise ValueError("Duplicate source document")
        if doc_id not in allowed_ids or snapshot["access"] != access_kind:
            raise ValueError("Snapshot is not an allowed CareerPilot OAuth source")
        text = snapshot["text"]
        if hashlib.sha256(text.encode()).hexdigest() != snapshot["sha256"]:
            raise ValueError("Snapshot integrity check failed")
        retrieved = datetime.fromisoformat(snapshot["retrieved_at"])
        if retrieved.tzinfo is None or not timedelta(0) <= now - retrieved <= timedelta(
            hours=max_age_hours
        ):
            raise ValueError("Source snapshot is stale or has an invalid timestamp")
        indexed[doc_id] = snapshot
    if set(indexed) != allowed_ids:
        raise ValueError("All configured source documents are required")

    def walk(value):
        if isinstance(value, dict):
            if {"document_id", "snapshot_sha256", "quote"} <= set(value):
                source = indexed.get(value["document_id"])
                if source is None or source["sha256"] != value["snapshot_sha256"]:
                    raise ValueError("Fact references a different source version")
                if value["quote"] not in source["text"]:
                    raise ValueError("Fact quote is not present in its source")
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(bundle.model_dump())
