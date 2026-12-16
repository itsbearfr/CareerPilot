"""One approved draft/replay; no sending, schedules, inbox scan or live tracker access."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.gmail_draft_only import DraftOnlyGmail, load_credentials  # noqa: E402
from app.outreach.controlled_draft import DraftApproval, run  # noqa: E402
from app.outreach.draft_preparation import DraftProposal, package_hash  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main():
    private = ROOT / "private/phase4_5"
    approval = DraftApproval.model_validate_json(
        (private / "gmail_draft_creation_approval.json").read_text("utf-8")
    )
    packet = json.loads((private / "gmail_stage3_package.json").read_text("utf-8"))
    proposal = DraftProposal.model_validate(packet["package"])
    if packet["package_sha256"] != package_hash(proposal):
        raise ValueError("package_file_changed")
    attachment = (private / "assets" / proposal.attachment.filename).read_bytes()
    approval.bind(proposal, attachment)  # Before credentials and any network operation.
    url = make_url(dotenv_values(ROOT / ".env")["DATABASE_URL"])
    if url.host not in {"localhost", "127.0.0.1"} or url.drivername != "postgresql+psycopg":
        raise ValueError("local_database_required")
    engine = create_engine(
        url.set(database="careerpilot_gmail_review"),
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT version_num FROM alembic_version")) != "0004":
                raise ValueError("existing_review_database_required")
        with httpx.Client(trust_env=False) as client:
            credentials, refreshed = load_credentials(
                ROOT / "private/google-oauth-client.json", approval, client
            )
            adapter = DraftOnlyGmail(client, credentials)
            result = run(sessionmaker(engine), proposal, attachment, approval, adapter)
            result.update(
                {
                    "account_verified": True,
                    "token_refreshed": refreshed,
                    "checked_at_utc": datetime.now(UTC).isoformat(),
                    "http_create_requests": adapter.create_requests,
                }
            )
        name = "gmail_draft_run_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f") + ".json"
        with (private / name).open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
        print(
            json.dumps(
                {
                    "verified": True,
                    "replay": result["replay"],
                    "http_create_requests": result["http_create_requests"],
                    "sending_enabled": False,
                }
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(
            "Draft operation stopped; inspect its durable state. "
            "No sending or automatic creation retry."
        )
        sys.exit(1)
