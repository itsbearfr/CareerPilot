"""One bounded, explicitly authorized Docs read; private staging only, no live activation."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.integrations.google_readonly import (  # noqa: E402
    INTEGRATION_SERVICE,
    ROLES,
    load_credentials,
    private_path,
    read_documents,
)


def main():
    directory = private_path(ROOT / "private/phase4_5", ROOT)
    manifest = json.loads((directory / "read_authorization.json").read_text("utf-8"))
    if manifest["operation"] != "one_controlled_three_doc_import":
        raise ValueError("invalid operation")
    now = datetime.now(UTC)
    if (
        not datetime.fromisoformat(manifest["authorized_at"])
        <= now
        < datetime.fromisoformat(manifest["expires_at"])
    ):
        raise ValueError("authorization window invalid")
    if set(manifest["resources"]) != {r + "_file_id" for r in ROLES}:
        raise ValueError("exact three roles required")
    # Exclusive output creation prevents silently replacing an already reviewed batch.
    target = directory / "snapshots.json"
    if target.exists():
        raise ValueError("existing import requires a separately authorized batch")
    credentials = load_credentials(
        private_path(ROOT / "private/google-oauth-client.json", ROOT),
        vault_service=INTEGRATION_SERVICE,
    )
    with httpx.Client(trust_env=False) as client:
        snapshots = read_documents(manifest["resources"], credentials, client)
    with target.open("x", encoding="utf-8") as handle:
        json.dump(snapshots, handle, ensure_ascii=False, indent=2)
    print("Three authorized Docs saved privately. Interpretation and live use remain unapproved.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never emit remote errors, validation inputs, tokens, document IDs or personal text.
        print(
            "Controlled import stopped. No live workflow activated; "
            "inspect configuration privately."
        )
        sys.exit(1)
