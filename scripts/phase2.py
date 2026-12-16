"""Read-only OAuth, document snapshots and local matching; never sends or submits."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.google_readonly import (  # noqa: E402
    ROLES,
    GoogleReadError,
    authorize,
    load_credentials,
    private_path,
    read_documents,
)
from app.matching.engine import match  # noqa: E402
from app.matching.inputs import PrivateBundle, validate_sources  # noqa: E402
from app.matching.providers import ModelError, OpenAIProvider, assisted_match  # noqa: E402
from app.matching.schemas import JobRequirements, MatchRequest  # noqa: E402
from pydantic import ValidationError  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["authorize", "fetch", "validate", "match"])
    parser.add_argument("--client", type=Path, default=ROOT / "private/google-oauth-client.json")
    parser.add_argument("--resources", type=Path, default=ROOT / "private/google-resources.json")
    parser.add_argument("--snapshots", type=Path, default=ROOT / "private/phase2/snapshots.json")
    parser.add_argument("--bundle", type=Path, default=ROOT / "private/phase2/bundle.json")
    parser.add_argument("--job", type=Path)
    parser.add_argument(
        "--duplicate-checked",
        action="store_true",
        help="Only set after checking existing application history",
    )
    parser.add_argument(
        "--use-openai",
        action="store_true",
        help="Explicit external model request; may incur provider charges",
    )
    args = parser.parse_args()
    for path in (args.client, args.resources, args.snapshots, args.bundle):
        private_path(path, ROOT)
    if args.command == "authorize":
        authorize(args.client)
        print("CareerPilot read-only consent stored in the OS credential vault.")
        return
    resources = json.loads(args.resources.read_text("utf-8"))
    if args.command == "fetch":
        credentials = load_credentials(args.client)
        with httpx.Client(trust_env=False) as client:
            snapshots = read_documents(resources, credentials, client)
        args.snapshots.parent.mkdir(parents=True, exist_ok=True)
        # Save one complete batch, never a partial successful subset.
        encoded = json.dumps(snapshots, indent=2, ensure_ascii=False)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        history = args.snapshots.parent / ("snapshots-" + stamp + ".json")
        history.write_text(encoded, encoding="utf-8")
        temporary = args.snapshots.with_suffix(".tmp")
        temporary.write_text(encoded, encoding="utf-8")
        temporary.replace(args.snapshots)
        print("Read three configured documents using CareerPilot OAuth; saved private snapshots.")
        return
    bundle = PrivateBundle.model_validate_json(args.bundle.read_text("utf-8"))
    snapshots = json.loads(args.snapshots.read_text("utf-8"))
    validate_sources(bundle, snapshots, {resources[r + "_file_id"] for r in ROLES})
    if args.command == "validate":
        print("Private inputs validated against current CareerPilot document snapshots.")
        return
    if args.job is None:
        parser.error("match requires --job pointing to reviewed job requirements JSON")
    job = JobRequirements.model_validate_json(args.job.read_text("utf-8"))
    request = MatchRequest(
        candidate=bundle.candidate,
        campaign=bundle.campaign,
        job=job,
        as_of=datetime.now(ZoneInfo(bundle.campaign.timezone)).date(),
        duplicate_known=False if args.duplicate_checked else None,
    )
    with httpx.Client(trust_env=False) as client:
        result = (
            assisted_match(
                request,
                OpenAIProvider(
                    os.environ.get("OPENAI_API_KEY", ""), os.environ.get("OPENAI_MODEL", ""), client
                ),
            )
            if args.use_openai
            else match(request)
        )
    target = private_path(args.bundle.parent / "last-match.json", ROOT)
    target.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "eligibility": result.eligibility,
                "score": result.score,
                "next_action": result.next_action,
                "mode": result.mode,
                "submission_owner": result.submission_owner,
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (GoogleReadError, ModelError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, ValidationError, KeyError):
        # Never print validation inputs, tokens, document text or raw provider errors.
        print(
            "Private inputs unavailable or invalid; check paths, schema and source versions.",
            file=sys.stderr,
        )
        sys.exit(1)
    except Exception:
        # OAuth/vault libraries can embed credential material in exception details.
        print(
            "Operation failed safely; check OAuth consent and OS vault availability.",
            file=sys.stderr,
        )
        sys.exit(1)
