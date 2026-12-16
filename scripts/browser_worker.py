"""One-shot local test worker. No production URL fallback, service, scheduler or migrations."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.browser.control import isolated, set_stop  # noqa: E402
from app.browser.worker import recover, run_once, status  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "status",
            "run-once",
            "run-mock",
            "reconcile-mock",
            "publish-mock",
            "recover",
            "stop",
            "resume",
        ],
        default="status",
        nargs="?",
    )
    parser.add_argument("--execute-local", action="store_true")
    parser.add_argument("--generation", type=int)
    parser.add_argument("--job")
    parser.add_argument("--version", type=int)
    args = parser.parse_args()
    url = make_url(os.environ["BROWSER_TEST_DATABASE_URL"])
    if (
        url.database != "careerpilot_test"
        or url.host not in {"localhost", "127.0.0.1"}
        or url.get_backend_name() != "postgresql"
    ):
        raise ValueError("isolated_browser_test_database_required")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    sessions = sessionmaker(engine)
    try:
        with sessions() as s:
            isolated(s)
        if not args.execute_local or args.command == "status":
            result = {**status(sessions), "dry_run": True}
        elif args.command == "run-once":
            r = run_once(sessions, mock_allowed=False)
            result = {"kind": r["kind"] if r else "no_eligible_job", "real_actions": 0}
        elif args.command == "recover":
            result = {"reconciled": recover(sessions), "retried": 0}
        elif args.command == "run-mock":
            from app.browser.supervised import run_owned

            if not args.job:
                raise ValueError("exact_mock_job_required")
            result = run_owned(sessions, args.job)
        elif args.command == "reconcile-mock":
            from app.browser.submission import reconcile

            if not args.job or args.version is None:
                raise ValueError("exact_mock_job_and_version_required")
            r = reconcile(sessions, args.job, actor="manual", expected_version=args.version)
            result = {"kind": r["kind"], "simulated": True, "real_actions": 0}
        elif args.command == "publish-mock":
            from app.browser.submission import publish

            result = {"local_publications": publish(sessions), "real_actions": 0}
        else:
            with sessions.begin() as s:
                result = set_stop(
                    s,
                    args.command == "stop",
                    args.generation,
                    reason="operator_stop" if args.command == "stop" else "local_test_resume",
                )
        print(json.dumps(result))
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Local browser command failed: " + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
