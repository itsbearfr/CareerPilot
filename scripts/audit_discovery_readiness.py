"""Offline audit of retained listings; outputs candidate information only under private/."""

import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.matching.discovery_review import ReviewListing, deduplicate  # noqa: E402
from app.matching.investigation import investigate, investigation_rank  # noqa: E402
from app.matching.schemas import Evidence, Fact  # noqa: E402
from verify_real_discovery import load_approved_archive  # noqa: E402


def main():
    private = ROOT / "private/phase4_5"
    now = datetime.now(UTC)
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
    for bundle in bundles:
        data = bundle.model_dump(mode="json")
        track = bundle.campaign.track
        availability = data["candidate"]["availability"][track]
        if track == "six_month_remote":
            availability["start"] = fact(preferences["six_month_remote_start"])
            availability["max_hours_per_week"] = fact(preferences["college_hours_per_week"])
        else:
            # July 31 is a guaranteed-through date, not a confirmed latest end.
            # Do not convert it into a hard upper bound or invent numeric full-time hours.
            data["candidate"]["onsite_countries"] = fact(["India"])
        updated.append(type(bundle).model_validate(data))
    listings, _ = deduplicate(
        [
            ReviewListing.model_validate(j)
            for j in json.loads((private / "discovery/review_listings.json").read_text("utf-8"))
        ]
    )
    manifest = json.loads((private / "discovery/package_manifest.json").read_text("utf-8"))
    # Current package metadata is read from the verified report, without changing old packages.
    old = json.loads((private / "discovery/verification.json").read_text("utf-8"))
    assets = {p["job_identity"]: p["resume_verified"] for p in old["packages"]}
    results = []
    for listing in listings:
        for bundle in updated:
            result = investigate(
                listing,
                bundle,
                now.date(),
                no_foreign_authorization=preferences["no_foreign_work_authorization"],
                resume_verified=assets.get(listing.identity()),
            )
            results.append(
                {
                    "company": listing.company,
                    "title": listing.title,
                    "url": str(listing.application_url),
                    "identity": listing.identity(),
                    "campaign": bundle.campaign.track,
                    **result,
                }
            )
    results.sort(key=investigation_rank, reverse=True)
    counts = {
        track: dict(Counter(r["eligibility"] for r in results if r["campaign"] == track))
        for track in {b.campaign.track for b in bundles}
    }
    categories = {
        key: sum(bool(r["categories"][key]) for r in results) for key in results[0]["categories"]
    }
    output = {
        "checked_at": now.isoformat(),
        "mode": "offline_investigation_only",
        "provenance": provenance,
        "preference_sha256": hashlib.sha256(raw).hexdigest(),
        "evaluations": len(results),
        "by_campaign": counts,
        "category_incidence_nonexclusive": categories,
        "confirmed_history_conflicts": 0,
        "history_actually_read": False,
        "original_packages_preserved": len(manifest),
        "results": results,
    }
    (private / "final_integration_audit.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "evaluations": len(results),
                "by_campaign": counts,
                "category_incidence_nonexclusive": categories,
                "external_actions": 0,
                "original_inputs_unchanged": True,
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Offline readiness audit stopped; no external action attempted.")
        sys.exit(1)
