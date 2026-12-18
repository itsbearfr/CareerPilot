"""Local review of evidence and missing preparation inputs, with no package writes."""

from datetime import UTC, datetime

from pydantic import Field

from app.applications.domain import digest
from app.matching.engine import match
from app.matching.schemas import Campaign, CandidateProfile, JobRequirements, MatchRequest
from app.opportunities.projections import project_catalog
from app.opportunities.search import policy_for
from app.profiles.schemas import Model, Write
from app.profiles.store import Conflict


class Preview(Write):
    key: str = Field(pattern="^[a-f0-9]{64}$")
    track: str | None = Field(default=None, pattern="^(summer_2027|six_month_remote)$")


class Advice(Model):
    verified_skills: list[str]
    missing_evidence: list[str]
    blockers: list[str]
    eligibility: str
    campaign_projection_hash: str | None
    submission_authorized: bool = False


def preview(view, body, catalog, original, reviews, prepare):
    if not view or body.expected_version != view.version:
        raise Conflict("stale_profile_reload")
    job = next((j for j in project_catalog(catalog) if j["key"] == body.key), None)
    if not job:
        raise Conflict("unknown_opportunity")
    track = body.track or view.preferences.track or "summer_2027"
    skills = [f for f in view.facts if f.kind == "skill" and f.status == "verified"]
    candidate = CandidateProfile(candidate_ref="local-preview")
    if skills:
        candidate = CandidateProfile(
            candidate_ref="local-preview",
            skills={
                "status": "verified",
                "value": [f.value for f in skills],
                "evidence": [
                    {
                        "document_id": "legacy-profile",
                        "snapshot_sha256": f.reference,
                        "quote": f.quote,
                    }
                    for f in skills
                ],
            },
        )
    now = datetime.now(UTC)
    result = match(
        MatchRequest(
            candidate=candidate,
            campaign=Campaign(
                campaign_id="local-read-only",
                track=track,
                paid_only=view.preferences.paid_only,
                domains=view.preferences.target_roles or ["Software Engineering"],
            ),
            job=JobRequirements(
                job_ref=body.key,
                description=(job.get("description") or job["title"])[:30000],
                mandatory_skills=job.get("mandatory_skills") or [],
            ),
            as_of=now.date(),
        )
    )
    policy = policy_for(job, track) if track in {"summer_2027", "six_month_remote"} else {}
    blockers = ["no_matching_preparation_policy"]
    if policy.get("preparation_permitted"):
        # Isolated scratch object only. Keep the host's approved snapshot, never V2 claims.
        package, _ = prepare({"packages": []}, job, track, reviews, original, now.isoformat())
        blockers = package["blockers"]
    elif policy:
        blockers = policy.get("hard_conflicts") or ["preparation_blocked"]
    return Advice(
        verified_skills=[f.value for f in skills],
        missing_evidence=result.missing_skills,
        eligibility=result.eligibility,
        blockers=blockers,
        campaign_projection_hash=digest(original) if original else None,
    )
