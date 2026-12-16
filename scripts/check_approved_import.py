"""Offline compatibility check of approved private inputs; no network or spreadsheet writes."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.applications.budgets import Limits  # noqa: E402
from app.integrations.approved_import import approved_overlay  # noqa: E402
from app.integrations.controlled_import import ImportReview, validate_review  # noqa: E402
from app.matching.inputs import PrivateBundle, validate_sources  # noqa: E402


def main():
    directory = ROOT / "private/phase4_5"
    approval = json.loads((directory / "interpretation_approval.json").read_text("utf-8"))
    raw = (directory / "review.json").read_bytes()
    if (
        approval.get("interpretation_approved") is not True
        or approval["review_sha256"] != hashlib.sha256(raw).hexdigest()
    ):
        raise ValueError("approval_does_not_match_import")
    review = ImportReview.model_validate_json(raw)
    snapshots = json.loads((directory / "snapshots.json").read_text("utf-8"))
    resources = json.loads((directory / "read_authorization.json").read_text("utf-8"))["resources"]
    validate_review(review, snapshots, set(resources.values()))
    overlay = approved_overlay(review)
    for bundle in overlay["bundles"]:
        validate_sources(PrivateBundle.model_validate(bundle), snapshots, set(resources.values()))
    limits = Limits.model_validate_json(
        (ROOT / "config/careerpilot_campaign_limits.json").read_text()
    )
    (directory / "approved_interpretation.json").write_text(
        json.dumps(overlay, indent=2), encoding="utf-8"
    )
    report = {
        "typed_campaigns": len(overlay["bundles"]),
        "answer_counts": [len(b["answers"]) for b in overlay["bundles"]],
        "additional_answers_blocked": len(overlay["blocked_answer_questions"]),
        "unresolved_categories": len(overlay["unresolved"]),
        "source_hash_and_quotes_valid": True,
        "original_review_unchanged": hashlib.sha256(
            (directory / "review.json").read_bytes()
        ).hexdigest()
        == approval["review_sha256"],
        "proposed_limits_schema_valid": True,
        "live_use_authorized": limits.live_authorized,
        "personal_data_published_to_sheet": False,
    }
    (ROOT / "docs/phase4_5_import_compatibility.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Private compatibility check stopped; no external action attempted.")
        sys.exit(1)
