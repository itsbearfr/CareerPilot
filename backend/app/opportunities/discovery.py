"""Existing evidence-bound discovery projection, independent of HTTP and charged ingestion."""

import json
import re
from copy import deepcopy
from datetime import UTC, datetime

from app.applications.domain import digest
from app.intelligence.tasks import baseline_extract
from app.matching.discovery_review import ReviewListing
from app.matching.inputs import PrivateBundle
from app.matching.investigation import investigate
from app.matching.schemas import Campaign, CandidateProfile, Evidence, JobRequirements


def evaluation_key(raw, profile):
    # Observation time is freshness evidence, not a changed employer requirement.
    def stable(value):
        if isinstance(value, dict):
            return {
                k: stable(v)
                for k, v in value.items()
                if k not in {"discovered_at", "observed_at", "last_seen_at"}
            }
        if isinstance(value, list):
            return [stable(v) for v in value]
        return value

    return digest(
        {
            "job": stable(raw),
            "profile": digest(profile),
            "rules": "deterministic-policy-v2",
        }
    )


def project(job, profile, *, as_of=None):
    """Evidence-preserving extraction; no claim that machine extraction is human review."""
    metadata = json.dumps(
        {"title": job.title, "location": job.location, "work_mode": job.work_mode, "listed": True},
        sort_keys=True,
    )
    description = (
        job.title + "\n" + (job.description or "")[:27000] + "\nProvider metadata: " + metadata
    )
    values = {"is_open": True, "is_internship": True}
    evidence = {"is_open": metadata, "is_internship": job.title}
    for pattern, domain in [
        (r"machine learning|\bml\b", "ML"),
        (r"\bai\b|genai|agent", "AI Engineering"),
        (r"data scien", "Data Science"),
        (r"engineer|developer", "Software Engineering"),
    ]:
        if re.search(pattern, job.title, re.I):
            values["domain"], evidence["domain"] = domain, job.title
            break
    mode = {"on-site": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(job.work_mode)
    if mode:
        values["work_mode"], evidence["work_mode"] = mode, metadata
    onsite = re.search(r"(?:full-time\s+)?onsite in (?:Bengaluru|Bangalore)", description, re.I)
    if onsite:
        values["work_mode"], evidence["work_mode"] = "onsite", onsite[0]
    # City names alone do not establish cross-border work eligibility.
    if re.search(r"\bIndia\b", job.location or "", re.I):
        values["work_country"], evidence["work_country"] = "India", metadata
        if mode == "remote":
            values["remote_countries"], evidence["remote_countries"] = ["India"], metadata
    extraction = baseline_extract(job.description or "")
    skills = []
    for item in extraction.requirements:
        if item.kind in {"required_skill", "preferred_skill"}:
            # A mentioned technology is a matching signal, not proof of a mandatory condition.
            skills.append(item.value)
        if item.kind == "compensation" and item.value.lower() == "unpaid":
            values["paid"], evidence["paid"] = False, item.quote
    pay = re.search(r"competitive internship stipend|paid internship", description, re.I)
    if pay and values.get("paid") is not False:
        values["paid"], evidence["paid"] = True, pay[0]
    values["preferred_skills"] = sorted(set(skills))
    if skills:
        evidence["preferred_skills"] = (job.description or "")[:27000]
    for quote in re.findall(r"[^\n.!?]*(?:required|must|mandatory)[^\n.!?]*", description, re.I):
        years = re.findall(r"\b20[23]\d\b", quote)
        if years and re.search(r"graduat|passing out", quote, re.I):
            interval = re.search(r"(20[23]\d)\s*[-–]\s*(20[23]\d)", quote)
            if interval and 0 <= int(interval[2]) - int(interval[1]) <= 6:
                years = list(range(int(interval[1]), int(interval[2]) + 1))
            values["graduation_years"] = sorted({int(y) for y in years})
            evidence["graduation_years"] = quote
    passing = re.search(r"passing out date between (20\d\d)\s*[-–]\s*(20\d\d)", description, re.I)
    if passing and 0 <= int(passing[2]) - int(passing[1]) <= 6:
        values["graduation_years"] = list(range(int(passing[1]), int(passing[2]) + 1))
        evidence["graduation_years"] = passing[0]
    requirements = JobRequirements(
        job_ref=job.external_id,
        description=description,
        evidence=evidence,
        **values,
        unresolved_requirements=["mandatory_employer_terms_not_fully_reviewed"],
    )
    listing = ReviewListing(
        source=job.source,
        board=job.board,
        external_id=job.external_id,
        company=job.company,
        title=job.title,
        location=job.location,
        source_url=job.source_metadata.get("hosted_url", str(job.application_url)),
        application_url=job.application_url,
        observed_at=job.discovered_at,
        source_sha256=digest(job.model_dump(mode="json")),
        requirements=requirements,
        link_status="listed",
    )
    candidate_data = deepcopy(profile.get("candidate", {}))
    candidate_data["availability"] = profile.get(
        "availability", candidate_data.get("availability", {})
    )
    # The dashboard uses a minimized approved-profile projection. Bind its retained facts
    # to that local snapshot, without claiming fresh Google/transcript verification.
    snapshot = digest(profile)

    def restore_projection_provenance(value):
        if isinstance(value, dict):
            if value.get("status") == "verified" and "value" in value and not value.get("evidence"):
                value["evidence"] = [
                    {
                        "document_id": "approved-local-profile-projection",
                        "snapshot_sha256": snapshot,
                        "quote": json.dumps(value["value"])[:3000],
                    }
                ]
            else:
                for child in value.values():
                    restore_projection_provenance(child)
        elif isinstance(value, list):
            for child in value:
                restore_projection_provenance(child)

    restore_projection_provenance(candidate_data)
    candidate = CandidateProfile.model_validate(candidate_data)
    matches = []
    for track in ("summer_2027", "six_month_remote"):
        bundle = PrivateBundle(
            candidate=candidate,
            campaign=Campaign(
                campaign_id="product-" + track,
                track=track,
                domains=["AI Engineering", "ML", "Software Engineering", "Data Science", "Backend"],
            ),
            campaign_evidence=[
                Evidence(
                    document_id="approved-product-policy",
                    snapshot_sha256=digest(track),
                    quote="Read-only matching; CareerPilot owns future execution separately.",
                )
            ],
        )
        result = investigate(
            listing,
            bundle,
            as_of or datetime.now(UTC).date(),
            no_foreign_authorization=True,
            resume_verified=None,
        )
        matches.append({"track": track, **result})
    return {
        "company": job.company,
        "title": job.title,
        "source": job.source,
        "board": job.board,
        "external_id": job.external_id,
        "location": job.location,
        "application_url": str(job.application_url),
        "observed_at": job.discovered_at.isoformat(),
        "description": job.description,
        "stipend": "paid"
        if values.get("paid") is True
        else "unpaid"
        if values.get("paid") is False
        else "unknown",
        "work_mode": values.get("work_mode"),
        "coverage": "aggregator_current_snapshot"
        if job.source_metadata.get("aggregator")
        else "official_api_current_snapshot",
        "original_employer_verification_required": job.source_metadata.get("aggregator", False),
        "source_metadata": job.source_metadata,
        "evaluation_work_keys": {
            track: evaluation_key(job.model_dump(mode="json"), profile) + ":" + track
            for track in ("summer_2027", "six_month_remote")
        },
        "is_fixture": False,
        "matching": matches,
        "extraction": extraction.model_dump(),
        "resume_family": "ai"
        if values.get("domain") in {"AI Engineering", "ML", "Data Science"}
        else "sde",
    }
