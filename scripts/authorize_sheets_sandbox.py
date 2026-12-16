"""Run only after explicit drive.file consent approval; creates no files in Google."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.integrations.sheets_oauth import SCOPES, authorize  # noqa: E402

if __name__ == "__main__":
    try:
        print("Opening CareerPilot per-file sandbox consent.", flush=True)
        authorize(ROOT / "private/google-oauth-client.json")
        (ROOT / "docs/phase4_5_sheets_consent.json").write_text(
            json.dumps(
                {
                    "completed_at_utc": datetime.now(UTC).isoformat(),
                    "scopes": list(SCOPES),
                    "stored_in_separate_os_vault": True,
                    "spreadsheet_created": False,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print("Sandbox spreadsheet consent stored securely.", flush=True)
    except Exception:
        print("Sandbox consent not stored. No spreadsheet operation attempted.", flush=True)
        sys.exit(1)
