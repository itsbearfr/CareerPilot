"""Offline real-listing verification in a dedicated local PostgreSQL review database.

No Google credentials, email/Sheets transport, browser automation or submission calls.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.applications.domain import digest  # noqa: E402
from app.applications.preparation import Question  # noqa: E402
from app.integrations.approved_import import approved_overlay  # noqa: E402
from app.integrations.controlled_import import ImportReview, validate_review  # noqa: E402
from app.matching.discovery_review import (  # noqa: E402
    ReviewListing,
    deduplicate,
    evaluate,
    persist_review,
    preferred_track,
    prepare_review,
)
from app.matching.inputs import PrivateBundle  # noqa: E402
from app.outreach.draft_preparation import DraftProposal, package_hash  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def load_approved_archive(private, now):
    approval = json.loads((private / "interpretation_approval.json").read_text("utf-8"))
    raw = (private / "review.json").read_bytes()
    if (
        not approval.get("interpretation_approved")
        or approval["review_sha256"] != hashlib.sha256(raw).hexdigest()
    ):
        raise ValueError("approved_input_hash_changed")
    review = ImportReview.model_validate_json(raw)
    snapshots = json.loads((private / "snapshots.json").read_text("utf-8"))
    dates = [datetime.fromisoformat(s["retrieved_at"]) for s in snapshots.values()]
    if any(d.tzinfo is None or d > now for d in dates):
        raise ValueError("invalid_archive_timestamp")
    resources = json.loads((private / "read_authorization.json").read_text("utf-8"))["resources"]
    # Verify immutable historical provenance at capture time, explicitly separate
    # from current freshness. This does not refresh evidence or renew Bear authority.
    validate_review(review, snapshots, set(resources.values()), now=max(dates))
    overlay = json.loads((private / "approved_interpretation.json").read_text("utf-8"))
    if overlay != approved_overlay(review):
        raise ValueError("approved_overlay_changed")
    return [PrivateBundle.model_validate(b) for b in overlay["bundles"]], {
        "provenance_valid": True,
        "frozen_approved_input": True,
        "max_snapshot_age_hours": round((now - min(dates)).total_seconds() / 3600, 2),
        "currently_fresh_24h": (now - min(dates)).total_seconds() <= 86400,
        "external_use_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize-review-database", action="store_true")
    args = parser.parse_args()
    private = ROOT / "private/phase4_5"
    folder = private / "discovery"
    now = datetime.now(UTC)
    bundles, provenance = load_approved_archive(private, now)
    raw = json.loads((folder / "review_listings.json").read_text("utf-8"))
    listings, duplicate_groups = deduplicate([ReviewListing.model_validate(j) for j in raw])
    limits = json.loads((ROOT / "config/careerpilot_campaign_limits.json").read_text("utf-8"))
    trial_config = json.loads(
        (ROOT / "config/discovery_verification_sources.json").read_text("utf-8")
    )
    if len(listings) * len(bundles) > limits["eligibility"] or limits["live_authorized"]:
        raise ValueError("review_evaluation_limit_exceeded")
    packet = json.loads((private / "gmail_stage3_package.json").read_text("utf-8"))
    proposal = DraftProposal.model_validate(packet["package"])
    approved_hash = json.loads((private / "gmail_draft_creation_approval.json").read_text("utf-8"))[
        "package_sha256"
    ]
    if (
        package_hash(proposal) != packet["package_sha256"]
        or packet["package_sha256"] != approved_hash
    ):
        raise ValueError("previous_approved_package_changed")
    confirmation = json.loads((private / "gmail_resume_fact_confirmation.json").read_text("utf-8"))
    resume = packet["package"]["attachment"]
    asset = (private / "assets" / resume["filename"]).read_bytes()
    if (
        confirmation["asset_sha256"] != resume["sha256"]
        or hashlib.sha256(asset).hexdigest() != resume["sha256"]
    ):
        raise ValueError("confirmed_resume_hash_changed")
    evaluations = []
    for listing in listings:
        tracks = {b.campaign.track: evaluate(listing, b, now.date()) for b in bundles}
        best = sorted(
            tracks,
            key=lambda t: (
                tracks[t]["eligibility"] != "ineligible",
                tracks[t]["advisory_score"],
                t == preferred_track(listing),
            ),
            reverse=True,
        )[0]
        evaluations.append(
            {"listing": listing.model_dump(mode="json"), "campaigns": tracks, "best_track": best}
        )
    # Rank distinct postings, and expose cross-location alternatives rather than
    # pretending they are independent application slots.
    ranked = sorted(
        evaluations,
        key=lambda r: (
            r["campaigns"][r["best_track"]]["eligibility"] != "ineligible",
            r["campaigns"][r["best_track"]]["advisory_score"],
        ),
        reverse=True,
    )
    top, seen = [], set()
    for r in ranked:
        group = r["listing"]["cross_post_group"] or r["listing"]["requirements"]["job_ref"]
        if group not in seen:
            top.append(r)
            seen.add(group)
        if len(top) == 10:
            break
    questions = [
        Question(key=f, text=f.replace("_", " ").title(), candidate_field=f)
        for f in ["full_name", "contact_email", "degree", "graduation_year", "skills"]
    ]
    questions += [
        Question(key="prior_internship", text="Have you completed a prior internship?"),
        Question(key="certifications", text="What certifications do you hold?"),
        Question(key="project", text="Walk me through an ML project and how you evaluated it."),
        Question(
            key="hours",
            text="Can you commit to these exact dates, weekly hours or time-zone overlap?",
            requires_confirmation=True,
        ),
        Question(
            key="consent",
            text="Can you attest, consent, complete verification or answer voluntary disclosures?",
            requires_confirmation=True,
        ),
    ]
    manifest_path = folder / "package_manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    selected = []
    for r in top:
        decision = r["campaigns"][r["best_track"]]
        if decision["eligibility"] == "ineligible" or decision["advisory_score"] < 50:
            continue
        if len(selected) >= min(trial_config["max_packages"], limits["preparation"]):
            break
        b = next(b for b in bundles if b.campaign.track == r["best_track"])
        listing = ReviewListing.model_validate(r["listing"])
        is_ai = listing.requirements.domain in {"AI Engineering", "Data Science"}
        key = listing.identity()
        input_hash = digest(
            {
                "listing": r["listing"],
                "bundle": b.model_dump(mode="json"),
                "decision": decision,
                "resume": resume if is_ai else None,
                "confirmation": confirmation,
            }
        )
        old = manifest.get(key)
        if old and old["input_hash"] == input_hash:
            path = folder / old["file"]
            data = json.loads(path.read_text("utf-8"))
            if (
                digest({k: v for k, v in data.items() if k != "package_hash"})
                != old["package_hash"]
            ):
                raise ValueError("stored_package_changed")
            selected.append(old)
            continue
        package = prepare_review(
            listing,
            b,
            decision,
            questions,
            resume if is_ai else None,
            asset if is_ai else b"",
            now,
            version=old["version"] + 1 if old else 1,
        )
        if not provenance["currently_fresh_24h"]:
            package.blockers.append("cached_sources_require_freshness_review_before_external_use")
            package.package_hash = package.content_hash()
        name = "package_" + key[:16] + "_v" + str(package.version) + ".json"
        with (folder / name).open("x", encoding="utf-8") as f:
            json.dump(package.model_dump(mode="json"), f, indent=2)
        entry = {
            "job_identity": key,
            "input_hash": input_hash,
            "version": package.version,
            "file": name,
            "package_hash": package.package_hash,
            "company": listing.company,
            "title": listing.title,
            "resume_verified": package.resume is not None,
            "blocker_count": len(package.blockers),
        }
        manifest[key] = entry
        selected.append(entry)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    summary = {
        "observations": len(raw),
        "unique_listings": len(listings),
        "duplicate_observations": len(raw) - len(listings),
        "campaign_evaluations": len(listings) * len(bundles),
        "packages": len(selected),
        "packages_with_verified_ai_resume": sum(p["resume_verified"] for p in selected),
        "eligibility": dict(
            Counter(r["campaigns"][r["best_track"]]["eligibility"] for r in evaluations)
        ),
        "score_distribution": dict(
            Counter(r["campaigns"][r["best_track"]]["score_category"] for r in evaluations)
        ),
        "by_campaign": {
            b.campaign.track: dict(
                Counter(r["campaigns"][b.campaign.track]["eligibility"] for r in evaluations)
            )
            for b in bundles
        },
        "legacy_scores_available": sum(
            r["campaigns"][r["best_track"]]["legacy_score"] is not None for r in evaluations
        ),
        "public_http_used_by_this_command": False,
        "google_requests": 0,
        "external_actions": 0,
        "live_campaign_reservations_changed": False,
    }
    report = {
        "summary": summary,
        "input_digest": digest(raw),
        "candidate_bundle_digest": digest([b.model_dump(mode="json") for b in bundles]),
        "evaluations": [
            {
                "job_identity": ReviewListing.model_validate(r["listing"]).identity(),
                "campaigns": r["campaigns"],
            }
            for r in evaluations
        ],
        "packages": [
            {"job_identity": p["job_identity"], "hash": p["package_hash"], "version": p["version"]}
            for p in selected
        ],
    }
    if args.initialize_review_database:
        engine = database("careerpilot_discovery_review")
    else:
        url = make_url(dotenv_values(ROOT / ".env")["DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.drivername != "postgresql+psycopg":
            raise ValueError("local_database_required")
        engine = create_engine(
            url.set(database="careerpilot_discovery_review"),
            hide_parameters=True,
            connect_args={"connect_timeout": 5},
        )
    try:
        with engine.connect() as c:
            if c.scalar(text("SELECT version_num FROM alembic_version")) != "0004":
                raise ValueError("review_schema_required")
        with Session(engine) as s, s.begin():
            first = persist_review(s, listings, report, now)
        with Session(engine) as s, s.begin():
            replay = persist_review(s, listings, report, now)
        with engine.connect() as c:
            assert all(
                c.scalar(text("SELECT count(*) FROM " + t)) == 0
                for t in [
                    "applications",
                    "application_attempts",
                    "queue_outbox",
                    "communication_outbox",
                    "budget_reservations",
                ]
            )
    finally:
        engine.dispose()
    full = {
        "checked_at": now.isoformat(),
        "summary": summary,
        "provenance": provenance,
        "first_persistence": first,
        "replay": replay,
        "duplicates": duplicate_groups,
        "top10": top,
        "evaluations": evaluations,
        "packages": selected,
    }
    (folder / "verification.json").write_text(json.dumps(full, indent=2), encoding="utf-8")
    (ROOT / "docs/phase4_5_discovery_verification.json").write_text(
        json.dumps(
            {
                **summary,
                "first_inserted": first["inserted"],
                "replay_inserted": replay["inserted"],
                "database": "careerpilot_discovery_review",
                "schema": "0004",
                "source_archive_provenance_valid": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Isolated discovery verification stopped; no external action attempted.")
        sys.exit(1)
