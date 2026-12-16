"""Operator-only binding of already approved credentials/assets; no network or action grants."""

import json
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.integrations.google_readonly import secure_vault


def readonly_outreach():
    value = secure_vault().get_password("CareerPilot.OutreachDatabase.v1", "runtime")
    url = make_url(value)
    if url.database != "careerpilot_outreach_pilot" or url.host not in {"127.0.0.1", "localhost"}:
        raise ValueError("existing_outreach_binding_required")
    return sessionmaker(
        create_engine(
            url,
            hide_parameters=True,
            connect_args={"connect_timeout": 5, "options": "-c default_transaction_read_only=on"},
        )
    )


def operator_config(path):
    config = json.loads(Path(path).read_text("utf-8"))
    asset = config["assets"]["ai"]
    if asset["status"] != "verified":
        raise ValueError("verified_asset_required")
    return {
        "storage_root": Path(__file__).resolve().parents[3] / "private/document_library/production",
        "outreach_sessions": readonly_outreach(),
        "approved_asset": {
            "path": config["asset_paths"][asset["sha256"]],
            "filename": asset["filename"],
            "sha256": asset["sha256"],
        },
    }
