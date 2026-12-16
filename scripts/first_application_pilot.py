"""Local journal CLI, not an application submitter. No Google or browser operations.

Requires an explicitly provisioned pilot DB. Never initializes or resets databases.
Request/package files and output must remain under private/. No personal data on stdout.
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.pilot.handoff import command, snapshot  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def private_path(value):
    path = Path(value).resolve()
    if not path.is_relative_to((ROOT / "private").resolve()):
        raise ValueError("private_path_required")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--request", help="Private JSON: event_id, expected_version, action, payload"
    )
    parser.add_argument("--asset", help="Exact separately authorized local PDF; no download")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = private_path(args.output)
    engine = create_engine(
        os.environ["PILOT_DATABASE_URL"], hide_parameters=True, connect_args={"connect_timeout": 5}
    )
    try:
        with Session(engine) as s, s.begin():
            if args.request:
                request = json.loads(private_path(args.request).read_text("utf-8"))
                asset = private_path(args.asset).read_bytes() if args.asset else None
                result = command(s, **request, now=datetime.now(UTC), asset=asset)
            else:
                result = snapshot(s)
        # DB commit precedes file write; after a lost output, replay the SAME event.
        # A replay is only a receipt, never permission to repeat an external action.
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("Private pilot journal receipt saved. No external action performed.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Driver and validation errors may include parameters; never print them here.
        print("Pilot operation failed; no external action attempted. Inspect private state.")
        raise SystemExit(1) from None
