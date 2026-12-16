"""Create exactly one approved integration spreadsheet; no retries on ambiguous creation."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.sheets_live_sandbox import ROOT_URL, TITLE, creation_body, request_json  # noqa: E402
from app.integrations.sheets_oauth import load  # noqa: E402


def main():
    directory = ROOT / "private/phase4_5"
    approval = json.loads((directory / "sheets_authorization.json").read_text("utf-8"))
    if approval.get("create_one_synthetic_sandbox") is not True:
        raise ValueError("creation_not_authorized")
    credentials = load(ROOT / "private/google-oauth-client.json")
    marker = uuid4().hex
    journal = directory / "sheet_creation.json"
    receipt = {
        "status": "creation_started_do_not_retry",
        "marker": marker,
        "title": TITLE,
        "at": datetime.now(UTC).isoformat(),
    }
    with journal.open("x", encoding="utf-8") as handle:
        json.dump(receipt, handle, indent=2)
    with httpx.Client(trust_env=False) as client:
        data = request_json(client, credentials, "POST", ROOT_URL, json=creation_body(marker))
    receipt.update(
        status="created", spreadsheet_id=data["spreadsheetId"], created_by_careerpilot=True
    )
    temporary = journal.with_suffix(".tmp")
    temporary.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    temporary.replace(journal)
    print("Created the separate sandbox spreadsheet. ID saved privately; no sharing changes.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Sandbox creation stopped. Inspect private creation journal before any retry.")
        sys.exit(1)
