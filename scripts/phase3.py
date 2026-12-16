"""Local sandbox verification/demo; no Google credentials, personal documents or live actions."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.applications.fixtures import scenario  # noqa: E402
from app.applications.service import Command, create_application, execute  # noqa: E402
from app.applications.sync import synchronize  # noqa: E402
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def database(name):
    if name not in {
        "careerpilot_test",
        "careerpilot_sandbox",
        "careerpilot_integration_sandbox",
        "careerpilot_gmail_review",
        "careerpilot_discovery_review",
    }:
        raise ValueError("sandbox_database_required")
    settings = dotenv_values(ROOT / ".env")
    url = make_url(settings["DATABASE_URL"])
    if url.host not in {"127.0.0.1", "localhost"} or url.drivername != "postgresql+psycopg":
        raise ValueError("local_postgres_required")
    admin = create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    with admin.connect() as connection:
        if not connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": name}
        ):
            # Identifier chosen solely from the two hardcoded names above.
            connection.execute(text("CREATE DATABASE " + name))
    admin.dispose()
    url = url.set(database=name)
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    os.environ["DISCOVERY_API_KEY"] = settings["DISCOVERY_API_KEY"]
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    return create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})


def demo(engine):
    sessions = sessionmaker(engine)
    now = datetime.now(UTC)
    data, p = scenario(now)
    data.candidate_ref = "sandbox-demo-" + uuid4().hex[:12]
    p.bundle["candidate"]["candidate_ref"] = data.candidate_ref
    with sessions.begin() as s:
        state = create_application(s, data, str(uuid4()), now)
    statuses = [state["status"]]
    for action, kwargs in [
        ("transition", {"target": "evaluating"}),
        ("prepare", {"preparation": p}),
        ("approve", {}),
    ]:
        c = Command(
            event_id=str(uuid4()),
            expected_version=state["version"],
            action=action,
            actor="careerpilot" if action == "prepare" else "manual",
            package_hash=state.get("package_hash"),
            **kwargs,
        )
        with sessions.begin() as s:
            state = execute(s, state["application_id"], c, now)
        statuses.append(state["status"])
    transport = MockSheetsTransport()
    adapter = SheetsQueueAdapter(transport)
    synchronize(sessions, adapter, now)
    # This is a test actor, not a replacement Dot or a call to Bear.
    row = next(
        json.loads(r[-2]) for r in adapter.read("Queue")[1:] if r[0] == state["application_id"]
    )
    claim = Command(
        event_id=str(uuid4()),
        expected_version=row["version"],
        actor="bear",
        action="claim",
        package_hash=row["package_hash"],
    )
    adapter.append_event(row["application_id"], claim.model_dump(mode="json"))
    synchronize(sessions, adapter, now)
    state = next(
        json.loads(r[-2]) for r in adapter.read("Queue")[1:] if r[0] == state["application_id"]
    )
    statuses.append(state["status"])
    result = Command(
        event_id=str(uuid4()),
        expected_version=state["version"],
        actor="bear",
        action="result",
        outcome="submitted",
        attempt_id=state["attempt_id"],
        evidence={
            "application_id": state["application_id"],
            "attempt_id": state["attempt_id"],
            "kind": "employer_receipt",
            "reference": "sandbox://evidence/demo-receipt",
            "receipt_id": "synthetic-receipt",
            "artifact_sha256": "b" * 64,
            "captured_at": now,
            "verified": True,
        },
    )
    adapter.append_event(state["application_id"], result.model_dump(mode="json"))
    synchronize(sessions, adapter, now)
    state = next(
        json.loads(r[-2]) for r in adapter.read("Queue")[1:] if r[0] == state["application_id"]
    )
    statuses.append(state["status"])
    replay = synchronize(sessions, adapter, now)
    report = {
        "mode": "sandbox",
        "database": "careerpilot_sandbox",
        "recorded_at": now.isoformat(),
        "states": statuses,
        "final": state,
        "replay": replay,
        "real_external_actions": 0,
        "transport": "in-memory Sheets values emulator; no network",
        "bear": "simulated queue consumer only",
    }
    (ROOT / "docs/phase3_demo_result.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    adapter.close()
    print(
        json.dumps(
            {
                "mode": "sandbox",
                "states": statuses,
                "replayed_events": replay["imported"],
                "real_external_actions": 0,
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["test", "demo"])
    args = parser.parse_args()
    os.chdir(ROOT)
    engine = database("careerpilot_test" if args.command == "test" else "careerpilot_sandbox")
    try:
        if args.command == "test":
            os.environ["TEST_DATABASE_URL"] = os.environ["DATABASE_URL"]
            import pytest

            result = pytest.main(["-q"])
            if result == 0:
                command.check(Config("alembic.ini"))
            return result
        demo(engine)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(
            "Sandbox command failed: "
            + type(exc).__name__
            + "; check local database availability.",
            file=sys.stderr,
        )
        sys.exit(1)
