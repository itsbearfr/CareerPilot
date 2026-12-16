"""Offline retained-payload ingestion and private matching; disposable transaction only."""

import argparse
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
from app.core.config import Settings, SourceConfig  # noqa: E402
from app.matching.discovery_review import ReviewListing, deduplicate  # noqa: E402
from app.matching.investigation import investigate  # noqa: E402
from app.matching.schemas import Evidence, Fact, JobRequirements  # noqa: E402
from app.models import DiscoveryRun, Job  # noqa: E402
from app.repositories.jobs import JobRepository  # noqa: E402
from app.schemas import NormalizedJob  # noqa: E402
from app.services.discovery import discover  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from verify_real_discovery import load_approved_archive  # noqa: E402

FOLDER = ROOT / "private/discovery_recovery_v1"


def review_job(job, response_hash):
    metadata = json.dumps(
        {"title": job.title, "work_mode": job.work_mode, "listed_in_public_api": True},
        sort_keys=True,
    )
    description = (job.description or "")[:27000] + "\nNormalized provider metadata: " + metadata
    evidence = {"is_open": metadata}
    values = {"is_open": True}
    mode = {"on-site": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(job.work_mode)
    if mode:
        values["work_mode"] = mode
        evidence["work_mode"] = metadata
    for pattern, domain in [
        (r"backend", "Backend"),
        (r"data scientist", "Data Science"),
        (r"\bml\b|machine learning", "ML"),
        (r"\bai\b|agent", "AI Engineering"),
        (r"engineer|\bsde\b", "Software Engineering"),
    ]:
        if re.search(pattern, job.title, re.I):
            values["domain"] = domain
            evidence["domain"] = job.title
            break
    # This is a title-domain classification, not a human requirements review. No
    # graduation, pay, hours, skills or India work permission inferred from city labels.
    requirements = JobRequirements(
        job_ref=job.external_id,
        description=description,
        evidence=evidence,
        unresolved_requirements=[
            "automated_requirement_extraction_incomplete",
            "internship_terms_not_advertised",
        ],
        **values,
    )
    return ReviewListing(
        source=job.source,
        board=job.board,
        external_id=job.external_id,
        company=job.company,
        title=job.title,
        location=job.location,
        source_url=job.source_metadata["hosted_url"],
        application_url=job.application_url,
        observed_at=job.discovered_at,
        source_sha256=response_hash,
        requirements=requirements,
        link_status="listed",
    )


def profile_bundles(now):
    private = ROOT / "private/phase4_5"
    bundles, provenance = load_approved_archive(private, now)
    raw = (private / "candidate_preferences_final_integration.json").read_bytes()
    preferences = json.loads(raw)
    evidence = Evidence(
        document_id="user-confirmation-final-integration",
        snapshot_sha256=hashlib.sha256(raw).hexdigest(),
        quote=raw.decode(),
    )

    def fact(value):
        return Fact(value=value, status="verified", evidence=[evidence]).model_dump(mode="json")

    updated = []
    for b in bundles:
        data = b.model_dump(mode="json")
        if b.campaign.track == "six_month_remote":
            a = data["candidate"]["availability"][b.campaign.track]
            a["start"] = fact(preferences["six_month_remote_start"])
            a["max_hours_per_week"] = fact(preferences["college_hours_per_week"])
        else:
            data["candidate"]["onsite_countries"] = fact(["India"])
        updated.append(type(b).model_validate(data))
    return updated, provenance, preferences


def database_check(journal):
    env = dotenv_values(ROOT / ".env")
    url = make_url(env["DATABASE_URL"])
    if url.host not in {"127.0.0.1", "localhost"} or url.drivername != "postgresql+psycopg":
        raise ValueError("isolated_local_database_required")
    url = url.set(database="careerpilot_test")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    jobs = [NormalizedJob.model_validate(j) for j in journal["jobs"]]
    settings = Settings(
        _env_file=None,
        database_url=url.render_as_string(hide_password=False),
        discovery_api_key="offline-isolated-verification-key-000000000000",
    )
    with engine.connect() as connection:
        if connection.scalar(text("select current_database()")) != "careerpilot_test":
            raise ValueError("test_database_required")
        if connection.scalar(text("select version_num from alembic_version")) != "0004":
            raise ValueError("test_revision_required_no_migration_authorized")
        before = [
            connection.scalar(select(func.count()).select_from(m)) for m in [Job, DiscoveryRun]
        ]
        connection.rollback()
        outer = connection.begin()
        sessions = sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
        try:

            class Captured:
                def fetch(self, source):
                    return FetchResult(
                        jobs, journal["received"], journal["skipped"], journal["evidence"]
                    )

            source = SourceConfig(
                id="recovery-captured-sarvam",
                adapter="ashby",
                board="sarvam",
                company="Sarvam",
                mode="live",
                live_enabled=True,
                provenance="Captured approved payload, offline transaction only",
            )
            first = discover(source, Captured(), sessions, settings)
            with sessions.begin() as s:
                rows = s.scalars(
                    select(Job).where(
                        Job.source == "ashby", Job.board == "sarvam", Job.is_fixture.is_(False)
                    )
                ).all()
                ids = {j.external_id: j.id for j in rows}
                replay = JobRepository(s).upsert(jobs)
                after_ids = dict(
                    s.execute(
                        select(Job.external_id, Job.id).where(
                            Job.source == "ashby", Job.board == "sarvam", Job.is_fixture.is_(False)
                        )
                    ).all()
                )
                run = s.get(DiscoveryRun, first.run_id)
                if ids != after_ids or run.counts["source_evidence"] != journal["evidence"]:
                    raise ValueError("persistence_evidence_mismatch")
                report = {
                    "database": "careerpilot_test",
                    "revision": "0004",
                    "first": first.model_dump(mode="json"),
                    "replay_inserted": replay[0],
                    "replay_updated": replay[1],
                    "stable_ids": True,
                    "source_evidence_exact": True,
                    "cross_source_review": run.counts.get("duplicate_reviews", []),
                }
        finally:
            outer.rollback()
        after = [
            connection.scalar(select(func.count()).select_from(m)) for m in [Job, DiscoveryRun]
        ]
        if after != before:
            raise ValueError("test_transaction_not_restored")
        report["rows_restored_after_rollback"] = True
    engine.dispose()
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--verify-offline", action="store_true")
    a = p.parse_args()
    if not a.verify_offline:
        print("Offline verification requires --verify-offline; no action taken.")
        return 0
    now = datetime.now(UTC)
    report = json.loads((FOLDER / "ashby.json").read_text(encoding="utf-8"))
    if report["status"] != "normalized_no_replay":
        raise ValueError("no_usable_source_payload")
    db = database_check(report)
    bundles, provenance, prefs = profile_bundles(now)
    fresh = [
        review_job(NormalizedJob.model_validate(j), report["requests"][0]["sha256"])
        for j in report["jobs"]
    ]
    retained, duplicates = deduplicate(
        [
            ReviewListing.model_validate(j)
            for j in json.loads(
                (ROOT / "private/phase4_5/discovery/review_listings.json").read_text(
                    encoding="utf-8"
                )
            )
        ]
    )
    if (len(fresh) + len(retained)) * len(bundles) > 200:
        raise ValueError("isolated_evaluation_limit")
    results = []
    for origin, listings in [("fresh_api", fresh), ("retained_not_refreshed", retained)]:
        for listing in listings:
            for bundle in bundles:
                decision = investigate(
                    listing,
                    bundle,
                    date(2026, 12, 6),
                    no_foreign_authorization=prefs["no_foreign_work_authorization"],
                    resume_verified=None,
                )
                results.append(
                    {
                        "origin": origin,
                        "company": listing.company,
                        "title": listing.title,
                        "url": str(listing.application_url),
                        "track": bundle.campaign.track,
                        "observed_at": listing.observed_at.isoformat(),
                        **decision,
                    }
                )
    output = {
        "mode": "private_offline_comparison_no_preparation_or_submission",
        "database": db,
        "profile_provenance": provenance,
        "results": results,
        "retained_duplicate_groups": duplicates,
        "evaluations": len(results),
        "new_packages": 0,
        "external_actions": 0,
    }
    (FOLDER / "offline_verification.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf-8"
    )
    summary = {
        "database": db,
        "fresh_listings": len(fresh),
        "retained_unique": len(retained),
        "evaluations": len(results),
        "new_packages": 0,
        "counts": {
            origin: dict(Counter(r["eligibility"] for r in results if r["origin"] == origin))
            for origin in ["fresh_api", "retained_not_refreshed"]
        },
    }
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("Offline verification stopped: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None
