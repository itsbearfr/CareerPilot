"""Bounded public discovery and read-only matching projected into the existing dashboard."""

import json
import re
import threading
from copy import deepcopy
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path

from fastapi import HTTPException

from app.adapters.standing import discover_product
from app.applications.domain import ApplicationError, digest
from app.applications.planning_budget import completed
from app.campaigns.company_discovery import project_companies
from app.core.config import Settings
from app.dashboard.product import state
from app.intelligence.tasks import baseline_extract
from app.matching.discovery_review import ReviewListing
from app.matching.inputs import PrivateBundle
from app.matching.investigation import investigate
from app.matching.schemas import Campaign, CandidateProfile, Evidence, JobRequirements
from app.schemas import NormalizedJob

ROOT = Path(__file__).resolve().parents[3]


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


def project(job, profile):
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
            datetime.now(UTC).date(),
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


def project_batch(s, report, profile, cached=()):
    """Retain completed evaluations when the daily ceiling stops a larger source batch."""
    new = []
    existing = {j.get("evaluation_cache_key"): j for j in cached if j.get("evaluation_cache_key")}
    # Interleave independent sources so a large aggregator cannot starve remote/other boards.
    groups = [[(r, j) for j in r.get("jobs", [])] for r in report["results"]]
    for group in zip_longest(*groups):
        for item in group:
            if item is None:
                continue
            result, raw = item
            key = evaluation_key(raw, profile)
            if key in existing:
                previous = deepcopy(existing[key])
                previous["observed_at"] = raw["discovered_at"]
                new.append(previous)
                result["evaluations_reused"] = result.get("evaluations_reused", 0) + 2
                continue
            job = NormalizedJob.model_validate(raw)
            try:
                with s.begin_nested():
                    for track in ("summer_2027", "six_month_remote"):
                        completed(s, "eligibility", key + ":" + track, key)
                    projected = project(job, profile)
                    if "application_url" in projected:
                        projected["evaluation_cache_key"] = key
                    new.append(projected)
                    result["evaluations_new"] = result.get("evaluations_new", 0) + 2
            except (ValueError, ApplicationError) as exc:
                result.setdefault("evaluation_gaps", []).append(type(exc).__name__)
    return new


def install(app, sessions, profile):
    mutex = threading.Lock()
    directory = ROOT / "private/product_discovery"
    overlay = directory / "catalog.json"

    def merge(rows):
        combined = {j["application_url"]: j for j in app.state.catalog}
        combined.update({j["application_url"]: j for j in rows})
        app.state.catalog = list(combined.values())

    if app.state.public_discovery_enabled and overlay.exists():
        merge(json.loads(overlay.read_text("utf-8")))

    @app.post("/api/product/discover")
    def refresh():
        if not app.state.public_discovery_enabled:
            raise HTTPException(409, "public_discovery_disabled_in_this_workspace")
        if not profile.get("candidate"):
            raise HTTPException(409, "verified_profile_required")
        if not mutex.acquire(blocking=False):
            raise HTTPException(409, "discovery_already_running")
        try:
            # Durable start/cooldown survives process loss. Never blindly replay an interrupted run.
            with sessions.begin() as s:
                row = state(s)
                data = deepcopy(row.data)
                if (
                    data.get("discovery_started_at")
                    and (
                        datetime.now(UTC) - datetime.fromisoformat(data["discovery_started_at"])
                    ).total_seconds()
                    < 900
                ):
                    raise HTTPException(409, "public_discovery_cooldown_15_minutes")
                data["discovery_started_at"] = datetime.now(UTC).isoformat()
                data["discovery_status"] = "running"
                row.data, row.version = data, row.version + 1
            settings = Settings(
                _env_file=None,
                database_url=sessions.kw["bind"].url.render_as_string(hide_password=False),
                discovery_api_key="product-public-read-only-no-api-secret-0000",
                source_config=ROOT / "config/product_discovery_sources.json",
                request_attempts=1,
            )
            from app.core.config import SourceFile

            with sessions.begin() as s:
                stored = state(s).data.get("discovery_sources")
            sources = (
                SourceFile.model_validate(stored).sources
                if stored
                else list(settings.sources().values())
            )
            report = discover_product(sessions, settings, sources, directory)
            with sessions.begin() as s:
                new = project_batch(s, report, profile, app.state.catalog)
                row = state(s)
                data = deepcopy(row.data)
                data["discovery_status"] = "complete"
                data["company_prospects"], company_report = project_companies(
                    data.get("company_prospects", []), report
                )
                data["company_prospect_projection"] = {"run_id": report["id"], **company_report}
                data["discovery_report"] = {k: v for k, v in report.items() if k != "requests"}
                # Keep large external descriptions in the source catalog, not duplicated UI state.
                for r in data["discovery_report"]["results"]:
                    r.pop("jobs", None)
                row.data, row.version = data, row.version + 1
            existing = json.loads(overlay.read_text("utf-8")) if overlay.exists() else []
            indexed = {j["application_url"]: j for j in existing}
            indexed.update({j["application_url"]: j for j in new})
            temporary = overlay.with_suffix(".tmp")
            temporary.write_text(json.dumps(list(indexed.values()), indent=2), "utf-8")
            temporary.replace(overlay)
            merge(new)
            return {
                "run_id": report["id"],
                "requests": len(report["requests"]),
                "evaluated": sum(r.get("evaluations_new", 0) for r in report["results"]),
                "evaluations_reused": sum(
                    r.get("evaluations_reused", 0) for r in report["results"]
                ),
                "projected_listings": len(new),
                "company_prospects": company_report,
                "results": data["discovery_report"]["results"],
                "submitted": 0,
            }
        finally:
            mutex.release()

    app.state.discovery_refresh = refresh
