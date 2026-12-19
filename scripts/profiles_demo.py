"""Local-only profile demo on the explicitly provisioned Phase 0 disposable service."""

import argparse
import os
import secrets
import sys
from pathlib import Path

from v2_baseline import ROOT, clean_environment, disposable_engine, initialize


def listings():
    return [
        {
            "company": "Fictional Lab",
            "title": title,
            "location": "Remote",
            "work_mode": "remote",
            "application_url": f"https://demo.invalid/jobs/{i}",
            "description": desc,
            "stipend": pay,
            "is_fixture": True,
            "matching": [],
            "observed_at": "2026-12-17T10:00:00+00:00",
            "source": "fixture",
            "external_id": str(i),
            "eligibility": "unconfirmed",
        }
        for i, (title, desc, pay) in enumerate(
            [
                ("Synthetic AI Engineering Intern", "Python and NLP", "paid"),
                ("Synthetic Backend Development Intern", "Python APIs", "unknown"),
                ("Synthetic Software Engineering Intern", "Backend tooling", "unpaid"),
            ]
        )
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize-disposable", action="store_true")
    parser.add_argument("--serve", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--aurora-connected", action="store_true", help="Use local data without sample listings"
    )
    modes.add_argument("--aurora", action="store_true", help="Mount built demo at /v2/")
    options = parser.parse_args()
    if not (options.serve or options.initialize_disposable):
        parser.print_help()
        return
    os.chdir(ROOT)
    env = clean_environment()
    os.environ.clear()
    os.environ.update(env)
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    from app.dashboard.api import create_dashboard
    from app.profiles.database import upgrade

    engine = disposable_engine()
    try:
        if options.initialize_disposable:
            initialize()
            upgrade(engine)
        if options.serve:
            token = secrets.token_urlsafe(40)
            port = 8017
            app = create_dashboard(
                engine,
                token,
                port=port,
                catalog=[] if options.aurora_connected else listings(),
                assistant_config={},
                profiles_enabled=True,
                aurora_enabled=options.aurora or options.aurora_connected,
                aurora_connected=options.aurora_connected,
            )
            launch = Path("private/profile-demo/OPEN.html")
            launch.parent.mkdir(parents=True, exist_ok=True)
            launch.write_text(
                '<!doctype html><meta name="referrer" content="no-referrer">'
                f'<a href="http://127.0.0.1:{port}/#{token}">Open synthetic CareerPilot</a>',
                "utf-8",
            )
            print("Open private/profile-demo/OPEN.html locally, then choose My profile.")
            if options.aurora or options.aurora_connected:
                print("After local sign-in, open http://127.0.0.1:8017/v2/ in the same browser.")
            uvicorn.run(app, host="127.0.0.1", port=port, access_log=False, log_level="warning")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Profile demo stopped.", type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None
