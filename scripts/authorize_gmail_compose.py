"""One explicit compose-consent/account checkpoint; never creates or sends Gmail content."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.gmail_compose_consent import ComposeConsentApproval, authorize  # noqa: E402
from app.integrations.google_readonly import private_path  # noqa: E402


def main():
    approval_path = private_path(ROOT / "private/phase4_5/gmail_compose_approval.json", ROOT)
    approval = ComposeConsentApproval.model_validate_json(approval_path.read_text("utf-8"))
    approval.check()
    output = ROOT / "docs/phase4_5_gmail_compose_consent.json"
    if output.exists():
        raise ValueError("existing_consent_receipt_requires_review")
    with httpx.Client(trust_env=False) as client:
        receipt = authorize(
            private_path(ROOT / "private/google-oauth-client.json", ROOT), approval, client
        )
    receipt["completed_at_utc"] = datetime.now(UTC).isoformat()
    with output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
    print(json.dumps(receipt))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Compose consent/account verification incomplete. No Gmail write attempted.")
        sys.exit(1)
