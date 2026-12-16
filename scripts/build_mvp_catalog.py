"""Offline ingestion and matching of approved captured public evidence. No HTTP surface."""

import hashlib
import json
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.adapters.base import FetchResult  # noqa: E402
from app.applications.domain import digest  # noqa: E402
from app.applications.preparation import Question  # noqa: E402
from app.core.config import Settings, SourceConfig  # noqa: E402
from app.matching.discovery_review import (  # noqa: E402
    ReviewListing,
    deduplicate,
    evaluate,
    prepare_review,
)
from app.matching.investigation import investigate  # noqa: E402
from app.matching.schemas import JobRequirements  # noqa: E402
from app.models import DiscoveryRun, Job  # noqa: E402
from app.repositories.jobs import JobRepository  # noqa: E402
from app.schemas import NormalizedJob  # noqa: E402
from app.services.discovery import discover  # noqa: E402
from local_mvp import engine_for_mvp  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from verify_recovery_offline import profile_bundles  # noqa: E402

FOLDER = ROOT / "private/discovery_pilot_v1"
INTERN = re.compile(r"\bintern(?:ship)?\b", re.I)


def sparse(job, source_hash):
    metadata = json.dumps(
        {"title": job.title, "work_mode": job.work_mode, "listed_in_public_api": True},
        sort_keys=True,
    )
    description = (job.description or "")[:27000] + "\nProvider metadata: " + metadata
    values, evidence = {"is_open": True}, {"is_open": metadata}
    if INTERN.search(job.title):
        values["is_internship"], evidence["is_internship"] = True, job.title
    for pattern, domain in [
        (r"\bML\b|machine learning", "ML"),
        (r"\bAI\b|GenAI", "AI Engineering"),
        (r"data scien", "Data Science"),
        (r"software|\bSDE\b", "Software Engineering"),
    ]:
        if re.search(pattern, job.title, re.I):
            values["domain"], evidence["domain"] = domain, job.title
            break
    if "PhD" in job.title:
        values["degrees"], evidence["degrees"] = ["phd"], job.title
    mode = {"on-site": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(job.work_mode)
    if mode:
        values["work_mode"], evidence["work_mode"] = mode, metadata
    return ReviewListing(
        source=job.source,
        board=job.board,
        external_id=job.external_id,
        company=job.company,
        title=job.title,
        location=job.location,
        source_url=job.source_metadata.get("hosted_url", str(job.application_url)),
        application_url=job.application_url,
        observed_at=job.discovered_at,
        source_sha256=source_hash,
        link_status="listed",
        requirements=JobRequirements(
            job_ref=job.external_id,
            description=description,
            evidence=evidence,
            **values,
            unresolved_requirements=["mandatory_employer_terms_not_fully_reviewed"],
        ),
    )


def main():
    journal = json.loads((FOLDER / "journal.json").read_text())
    if journal["status"] != "completed_no_replay":
        raise ValueError("pilot_incomplete")
    engine = engine_for_mvp()
    sessions = sessionmaker(engine)
    sources = list(journal["sources"])
    sarvam = json.loads((ROOT / "private/discovery_recovery_v1/ashby.json").read_text())
    sources.append(
        {
            "company": "Sarvam",
            "adapter": "ashby",
            "coverage": "retained_recovery",
            "jobs": sarvam["jobs"],
            "received": sarvam["received"],
            "skipped": 0,
        }
    )
    bundles, provenance, preferences = profile_bundles(datetime.now(UTC))
    catalog, listings, ingestion = [], [], []
    for source in sources:
        raw = source.get("jobs", [])
        if not raw:
            continue
        jobs = [NormalizedJob.model_validate(j) for j in raw]
        hashes = [r.get("sha256") for r in journal["requests"] if r["company"] == source["company"]]
        source_hash = next((h for h in hashes if h), sarvam["requests"][0]["sha256"])
        evidence = {
            "coverage": source["coverage"],
            "source_hashes": hashes,
            "closure_inferred": False,
            "captured_only": True,
        }
        with sessions() as s:
            existing = s.scalar(
                select(DiscoveryRun).where(DiscoveryRun.source_id == "mvp-" + jobs[0].board)
            )
        if existing is None:

            class Captured:
                def fetch(self, config, jobs=jobs, source=source, evidence=evidence):
                    return FetchResult(jobs, source["received"], source["skipped"], evidence)

            settings = Settings(
                _env_file=None,
                database_url=engine.url.render_as_string(hide_password=False),
                discovery_api_key="offline-mvp-catalog-only-000000000000000",
            )
            config = SourceConfig(
                id="mvp-" + jobs[0].board,
                adapter=jobs[0].source,
                board=jobs[0].board,
                company=jobs[0].company,
                mode="live",
                live_enabled=True,
                provenance="Approved captured data only",
            )
            first = discover(config, Captured(), sessions, settings).model_dump(mode="json")
        else:
            first = {"already_ingested": True, "recorded_run_counts": existing.counts}
        with sessions.begin() as s:
            before = dict(
                s.execute(
                    select(Job.external_id, Job.id).where(
                        Job.source == jobs[0].source, Job.board == jobs[0].board
                    )
                ).all()
            )
            inserted, updated = JobRepository(s).upsert(jobs)
            after = dict(
                s.execute(
                    select(Job.external_id, Job.id).where(
                        Job.source == jobs[0].source, Job.board == jobs[0].board
                    )
                ).all()
            )
            if inserted or before != after:
                raise ValueError("replay_integrity_failure")
        ingestion.append(
            {
                "company": source["company"],
                "first": first,
                "replay_inserted": inserted,
                "replay_updated": updated,
                "stable_ids": True,
            }
        )
        for job in jobs:
            catalog.append(
                {
                    "company": job.company,
                    "title": job.title,
                    "source": job.source,
                    "board": job.board,
                    "external_id": job.external_id,
                    "location": job.location,
                    "application_url": str(job.application_url),
                    "observed_at": job.discovered_at.isoformat(),
                    "coverage": source["coverage"],
                    "is_fixture": False,
                    "eligibility": "not_evaluated",
                    "score": None,
                    "publication_date": str(job.published_at) if job.published_at else None,
                }
            )
            if INTERN.search(job.title):
                listings.append(sparse(job, source_hash))
    # Refresh only explicitly retained role observations whose exact source page was approved.
    # Carry each typed fact only if its original quoted evidence is still present in the new text.
    retained = [
        ReviewListing.model_validate(r)
        for r in json.loads((ROOT / "private/phase4_5/discovery/review_listings.json").read_text())
    ]
    for source in sources:
        if source.get("status") != "document_observed":
            continue
        for old in retained:
            if str(old.source_url).rstrip("/") != source["url"].rstrip("/"):
                continue
            description = " ".join(source["text"].split())[:30000]
            evidence = {k: v for k, v in old.requirements.evidence.items() if v in description}
            values = {
                k: old.requirements.model_dump()[k]
                for k in evidence
                if k in JobRequirements.model_fields
            }
            values.pop("is_open", None)
            evidence.pop("is_open", None)  # A retained page is not proof of vacancy acceptance.
            observed_facts = json.loads((ROOT / "config/mvp_captured_role_facts.json").read_text())
            for field, (value, quote) in observed_facts.get(source["company"], {}).items():
                if quote in description:
                    values[field], evidence[field] = value, quote
            r = old.model_copy(
                update={
                    "requirements": JobRequirements(
                        job_ref=old.requirements.job_ref,
                        description=description,
                        evidence=evidence,
                        unresolved_requirements=["vacancy_acceptance_unverified"],
                        **values,
                    ),
                    "observed_at": datetime.fromisoformat(journal["started_at"]),
                    "source_sha256": next(
                        r["sha256"] for r in journal["requests"] if r["url"] == source["url"]
                    ),
                    "season": "summer_2026" if "Summer 2026" in description else None,
                    "season_quote": "Summer 2026" if "Summer 2026" in description else None,
                    "remote_conditional_quote": None,
                    "cross_post_group": None,
                    "cross_post_quote": None,
                    "link_status": "unverified",
                }
            )
            listings.append(ReviewListing.model_validate(r.model_dump()))
            catalog.append(
                {
                    "company": r.company,
                    "title": r.title,
                    "source": "official",
                    "location": r.location,
                    "application_url": str(r.application_url),
                    "observed_at": r.observed_at.isoformat(),
                    "coverage": "role_text_only",
                    "is_fixture": False,
                }
            )
    listings, duplicates = deduplicate(listings)
    if len(listings) * len(bundles) > 200:
        raise ValueError("evaluation_budget_exceeded")
    results = []
    scored = []
    for listing in listings:
        for bundle in bundles:
            result = investigate(
                listing,
                bundle,
                date(2026, 12, 6),
                no_foreign_authorization=preferences["no_foreign_work_authorization"],
                resume_verified=None,
            )
            results.append(
                {
                    "company": listing.company,
                    "title": listing.title,
                    "url": str(listing.application_url),
                    "track": bundle.campaign.track,
                    **result,
                }
            )
            scored.append((listing, bundle, evaluate(listing, bundle, date(2026, 12, 6))))
        relevant = [r for r in results if r["url"] == str(listing.application_url)]
        best = max(relevant, key=lambda r: (r["eligibility"] == "uncertain", r["alignment_score"]))
        for row in catalog:
            if row["application_url"] == str(listing.application_url):
                row.update(
                    score=best["alignment_score"],
                    eligibility=best["eligibility"],
                    matching=relevant,
                    resume_family="ai"
                    if listing.requirements.domain in {"AI Engineering", "ML", "Data Science"}
                    else "sde",
                )
    catalog.sort(key=lambda j: (not bool(INTERN.search(j["title"])), -(j.get("score") or 0)))
    # Private review packages remain detached from all execution queues and reservations.
    package_folder = FOLDER / "review_packages"
    package_folder.mkdir(exist_ok=True)
    manifest_file = package_folder / "manifest.json"
    manifest = json.loads(manifest_file.read_text()) if manifest_file.exists() else {}
    private = ROOT / "private/phase4_5"
    attachment = json.loads((private / "gmail_stage3_package.json").read_text())["package"][
        "attachment"
    ]
    confirmation = json.loads((private / "gmail_resume_fact_confirmation.json").read_text())
    # Only the already approved exact AI asset. No directory search or résumé substitution.
    registered = json.loads((private / "gmail_resume_access.json").read_text("utf-8"))
    filename = registered["requested_filename"]
    asset_path = (private / "assets" / filename).resolve()
    if attachment["filename"] != filename or asset_path.parent != (private / "assets").resolve():
        raise ValueError("unexpected_approved_asset")
    asset = asset_path.read_bytes()
    if (
        hashlib.sha256(asset).hexdigest() != attachment["sha256"]
        or confirmation["asset_sha256"] != attachment["sha256"]
    ):
        raise ValueError("approved_resume_integrity_changed")
    packaged, seen = [], set()
    for listing, bundle, decision in sorted(scored, key=lambda r: -r[2]["advisory_score"]):
        if len(packaged) >= 5:
            break
        key = listing.identity()
        if (
            key in seen
            or decision["eligibility"] == "ineligible"
            or decision["advisory_score"] < 50
        ):
            continue
        seen.add(key)
        ai = listing.requirements.domain in {"AI Engineering", "ML", "Data Science"}
        inputs = digest(
            {
                "listing": listing.model_dump(mode="json"),
                "bundle": bundle.model_dump(mode="json"),
                "decision": decision,
                "attachment": attachment if ai else None,
            }
        )
        old = manifest.get(key)
        if old and old["input_hash"] == inputs:
            package = json.loads((package_folder / old["file"]).read_text())
            if (
                digest({k: v for k, v in package.items() if k != "package_hash"})
                != old["package_hash"]
            ):
                raise ValueError("private_review_integrity_changed")
            packaged.append(old)
            continue
        questions = [
            Question(key="skills", text="Verified technical skills", candidate_field="skills"),
            Question(key="degree", text="Degree", candidate_field="degree"),
            Question(
                key="availability",
                text="Confirm employer dates and weekly hours",
                requires_confirmation=True,
            ),
            Question(
                key="declarations",
                text="Personal declarations and assessments",
                requires_confirmation=True,
            ),
        ]
        package = prepare_review(
            listing,
            bundle,
            decision,
            questions,
            attachment if ai else None,
            asset if ai else b"",
            datetime.now(UTC),
            version=old["version"] + 1 if old else 1,
        )
        package.blockers.append("fresh_history_and_human_requirements_review_required")
        if not provenance["currently_fresh_24h"]:
            package.blockers.append("cached_profile_requires_freshness_review_before_external_use")
        package.package_hash = package.content_hash()
        filename = f"{key[:16]}_v{package.version}.json"
        with (package_folder / filename).open("x", encoding="utf-8") as f:
            json.dump(package.model_dump(mode="json"), f, indent=2)
        entry = {
            "company": listing.company,
            "title": listing.title,
            "url": str(listing.application_url),
            "version": package.version,
            "file": filename,
            "package_hash": package.package_hash,
            "input_hash": inputs,
            "blockers": package.blockers,
            "resume_verified": package.resume is not None,
            "submission_authorized": False,
        }
        manifest[key] = entry
        packaged.append(entry)
        if len(packaged) >= 5:
            break
    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    report = {
        "database": "careerpilot_mvp_test",
        "ingestion": ingestion,
        "api_listings_new": sum(len(s.get("jobs", [])) for s in journal["sources"]),
        "retained_sarvam": len(sarvam["jobs"]),
        "catalog_records": len(catalog),
        "unique_review_listings": len(listings),
        "cross_post_reviews": duplicates,
        "evaluations": len(results),
        "eligibility": dict(Counter(r["eligibility"] for r in results)),
        "private_blocked_review_packages": len(packaged),
        "live_actions": 0,
        "source_gets": len(journal["requests"]),
        "profile_provenance": provenance,
        "results": results,
    }
    (FOLDER / "catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    (FOLDER / "matching.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    sanitized = {k: v for k, v in report.items() if k not in {"profile_provenance", "results"}}
    (ROOT / "docs/mvp_discovery_verification.json").write_text(
        json.dumps(sanitized, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in sanitized.items() if k != "ingestion"}))
    engine.dispose()


if __name__ == "__main__":
    main()
