"""Explicit Docs-only browser consent; never imports documents or reads the Phase 2 token."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.integrations.google_readonly import (  # noqa: E402
    INTEGRATION_SERVICE,
    SCOPES,
    authorize,
    private_path,
)


def main():
    client = private_path(ROOT / "private/google-oauth-client.json", ROOT)
    print(
        "Opening CareerPilot Google Docs read-only consent. Choose your internship account.",
        flush=True,
    )
    authorize(client, vault_service=INTEGRATION_SERVICE)
    report = {
        "completed_at_utc": datetime.now(UTC).isoformat(),
        "result": "consent_completed_and_stored",
        "requested_and_validated_scopes": list(SCOPES),
        "credential_storage": "supported OS credential vault",
        "namespace": INTEGRATION_SERVICE,
        "phase2_vault_written": False,
        "account_selection": "user-selected in browser; identity not independently verified",
        "documents_read": 0,
        "refresh_tested": False,
    }
    (ROOT / "docs/phase4_5_oauth_consent.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "CareerPilot Phase 4.5 read-only consent stored securely. No documents were read.",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # OAuth errors can contain tokens/codes; never echo their details or tracebacks.
        print(
            "Consent not completed or securely stored; no document import was attempted.",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(1)
