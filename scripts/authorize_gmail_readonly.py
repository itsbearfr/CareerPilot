"""Stage 1 only. Requires explicit private scope/browser/profile approval; no inbox access."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.gmail_readonly_oauth import SCOPES, ConsentApproval, authorize  # noqa: E402
from app.integrations.google_readonly import private_path  # noqa: E402


def main():
    approval_path = private_path(ROOT / "private/phase4_5/gmail_consent_approval.json", ROOT)
    approval = ConsentApproval.model_validate_json(approval_path.read_text("utf-8"))
    approval.check()
    with httpx.Client(trust_env=False) as client:
        authorize(private_path(ROOT / "private/google-oauth-client.json", ROOT), approval, client)
    receipt = {
        "completed_at_utc": datetime.now(UTC).isoformat(),
        "scopes": list(SCOPES),
        "designated_account_verified": True,
        "stored_in_separate_os_vault": True,
        "messages_read": 0,
        "drafts_created": 0,
        "emails_sent": 0,
    }
    (ROOT / "docs/phase4_5_gmail_consent.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )
    print("Gmail read-only grant stored; designated account verified. No messages read.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Gmail consent/account verification not completed. No inbox operation attempted.")
        sys.exit(1)
