"""Run Phase 0 checks in a clean environment against the dedicated disposable service.

No Docker/service activation, credential lookup, private configuration or real providers.
See docs/v2/REGRESSION_BASELINE.md for provisioning and exact reproduction commands.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "private/phase0"
SYSTEM_ENV = {
    "SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
    "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "SYSTEMDRIVE",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
}


def clean_environment():
    if (ROOT / ".env").exists():
        raise ValueError("use_a_clean_checkout_without_operator_env_file")
    env = {k: v for k, v in os.environ.items() if k.upper() in SYSTEM_ENV}
    url = os.environ.get("TEST_DATABASE_URL", "")
    env.update(
        PYTHONPATH=str(ROOT / "backend"), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
        PLAYWRIGHT_BROWSERS_PATH=str(ROOT / "private/phase5/browsers"),
        DISCOVERY_API_KEY="phase0-synthetic-key-" + "x" * 40,
        DATABASE_URL=url, TEST_DATABASE_URL=url, BROWSER_TEST_DATABASE_URL=url,
        OUTREACH_DATABASE_URL=url, PILOT_DATABASE_URL=url,
    )
    return env


def disposable_engine():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    url = make_url(os.environ["TEST_DATABASE_URL"])
    if (
        url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
        or url.port != 55436 or url.database != "careerpilot_test"
        or url.username != "phase0_test"
    ):
        raise ValueError("dedicated_phase0_disposable_endpoint_required")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    with engine.connect() as connection:
        identity = connection.execute(text(
            "SELECT current_database(), current_user, pg_get_userbyid(datdba), "
            "shobj_description(oid, 'pg_database') FROM pg_database "
            "WHERE datname=current_database()"
        )).one()
        if tuple(identity) != (
            "careerpilot_test", "phase0_test", "phase0_test", "careerpilot-phase0-disposable"
        ):
            raise ValueError("disposable_database_owner_and_purpose_required")
    return engine


def initialize():
    from alembic import command
    from alembic.config import Config

    engine = disposable_engine()
    engine.dispose()
    # The existing browser test creates a child here with parents=False.
    (ROOT / "private/milestone2_readiness").mkdir(parents=True, exist_ok=True)
    for ini in ("alembic.ini", "browser_alembic.ini", "outreach_alembic.ini", "pilot_alembic.ini"):
        command.upgrade(Config(str(ROOT / ini)), "head")


class CollectionReport:
    def pytest_collection_finish(self, session):
        rows = []
        for item in session.items:
            markers = sorted({m.name for m in item.iter_markers()})
            rows.append({
                "id": item.nodeid,
                "integration": "integration" in markers,
                "browser": "browser" in markers,
                "database_fixture": bool({"db", "database", "browser_db"} & set(item.fixturenames)),
            })
        (OUTPUT / "collection.json").write_text(json.dumps(rows, indent=2), "utf-8")


def child(mode, paths):
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "backend"))
    if mode != "collect":
        initialize()
    if mode == "performance":
        from v2_performance import run

        run()
        return 0
    import pytest

    args = ["-q", *(paths or ["backend/tests"])]
    if mode == "collect":
        args.append("--collect-only")
    else:
        args += ["-ra", "--tb=short", f"--junitxml={OUTPUT / (mode + '.xml')}"]
        if mode in {"unit", "integration", "browser"}:
            args += ["-m", {
                "unit": "not integration and not browser",
                "integration": "integration", "browser": "browser",
            }[mode]]
    return pytest.main(args, plugins=[CollectionReport()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=[
        "collect", "unit", "integration", "browser", "full", "targeted", "performance"
    ])
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    for value in args.paths:
        path = (ROOT / value.split("::")[0]).resolve()
        if not path.is_relative_to(ROOT / "backend/tests"):
            parser.error("only repository tests are supported")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.child:
        return child(args.mode, args.paths)
    with (OUTPUT / f"{args.mode}.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [sys.executable, str(Path(__file__)), args.mode, *args.paths, "--child"],
            cwd=ROOT, env=clean_environment(), stdout=log, stderr=subprocess.STDOUT,
        )
    print((OUTPUT / f"{args.mode}.log").read_text("utf-8")[-6500:])
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
