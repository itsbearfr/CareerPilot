"""Read one explicitly approved exact-ID historical batch; no search or Gmail writes."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.applications.domain import digest  # noqa: E402
from app.integrations.gmail_controlled_read import MessageReadApproval, fetch_approved_messages  # noqa: E402
from app.integrations.gmail_readonly_oauth import load_and_verify  # noqa: E402


def main():
    directory = ROOT / "private/phase4_5"
    approval = MessageReadApproval.model_validate_json(
        (directory / "gmail_message_read_approval.json").read_text("utf-8")
    )
    approval.check()
    output = directory / "gmail_historical_messages.json"
    if output.exists():
        raise ValueError("existing_batch_requires_review")
    with httpx.Client(trust_env=False) as client:
        credentials, _ = load_and_verify(
            ROOT / "private/google-oauth-client.json", approval.expected_account, client
        )
        messages = fetch_approved_messages(client, credentials, approval)
    result = {
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
        "historical_test_only": True,
        "account": approval.expected_account,
        "approval_hash": digest(approval.model_dump(mode="json")),
        "messages": [{"resource": m, "sha256": digest(m)} for m in messages],
    }
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(
        "Approved historical message batch saved privately. "
        "No Gmail writes or linked-resource access."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Controlled historical-message read stopped; no inbox search or write attempted.")
        sys.exit(1)
