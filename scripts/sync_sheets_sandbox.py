"""One explicit synchronization pass for the approved synthetic Sheet trial; no schedule."""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.applications.sync import synchronize  # noqa: E402
from app.integrations.sheets_live_sandbox import LiveSandboxSheets  # noqa: E402
from app.integrations.sheets_oauth import load  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main():
    directory = ROOT / "private/phase4_5"
    approval = json.loads((directory / "sheets_authorization.json").read_text("utf-8"))
    if approval.get("create_one_synthetic_sandbox") is not True:
        raise ValueError()
    receipt = json.loads((directory / "sheet_creation.json").read_text("utf-8"))
    run = json.loads((directory / "sheet_trial_run.json").read_text("utf-8"))
    credentials = load(ROOT / "private/google-oauth-client.json")
    engine = database("careerpilot_integration_sandbox")
    last = [0.0]

    def pace(_):
        time.sleep(max(0, 1.1 - (time.monotonic() - last[0])))
        last[0] = time.monotonic()

    try:
        with httpx.Client(trust_env=False, event_hooks={"request": [pace]}) as client:
            adapter = LiveSandboxSheets(
                client, credentials, receipt, run["application_ids"].values()
            )
            print(json.dumps(synchronize(sessionmaker(engine), adapter)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Controlled synchronization stopped; inspect private sandbox state before retry.")
        sys.exit(1)
