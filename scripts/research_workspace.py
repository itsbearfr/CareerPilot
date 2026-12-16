"""Private local document workspace; read-only production feeds, no campaign executor.

Uses the existing disposable MVP database for new document/chat metadata until the
operator approves production activation. Does not start n8n, migrate or send anything.
"""

import json
import os
import secrets
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.assistant.catalog import LiveCatalog  # noqa: E402
from app.assistant.outreach_bridge import OutreachBridge  # noqa: E402
from app.dashboard.api import create_dashboard  # noqa: E402
from app.integrations.google_readonly import secure_vault  # noqa: E402
from local_mvp import approved_product_inputs, engine_for_mvp  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def read_only(service, expected):
    secret = secure_vault().get_password(service, "runtime")
    parsed = make_url(secret)
    if parsed.database != expected or parsed.host not in {"127.0.0.1", "localhost"}:
        raise ValueError("existing_database_binding_required")
    return sessionmaker(
        create_engine(
            parsed,
            hide_parameters=True,
            connect_args={"connect_timeout": 5, "options": "-c default_transaction_read_only=on"},
            pool_size=1,
            max_overflow=0,
            pool_timeout=10,
            pool_pre_ping=True,
        )
    )


def build(port=8016):
    os.chdir(ROOT)
    operations = read_only("CareerPilot.ApplicationDatabase.v1", "careerpilot_applications")
    outreach = read_only("CareerPilot.OutreachDatabase.v1", "careerpilot_outreach_pilot")
    engine = engine_for_mvp(False)
    config = json.loads(
        (ROOT / "private/completion_20261209/runtime_config.json").read_text("utf-8")
    )
    profile = approved_product_inputs()["profile"]
    catalog_reader = LiveCatalog(
        operations, profile, ROOT / "private/product_discovery/catalog.json"
    )
    catalog, _ = catalog_reader.snapshot()
    private = ROOT / f"private/research-{port}"
    private.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    (private / "access.json").write_text(json.dumps({"token": token}), "utf-8")
    (private / "OPEN_DASHBOARD.html").write_text(
        '<!doctype html><meta name="referrer" content="no-referrer"><title>CareerPilot</title>'
        "<h1>CareerPilot private workspace</h1><p>Chat, internship links, private CV tools and "
        "campaign activity. Email commands use the existing executor only when enabled.</p>"
        f'<a href="http://127.0.0.1:{port}/#{token}">Open CareerPilot</a>',
        "utf-8",
    )
    # Reuse the already verified AI asset; never search for another résumé.
    approved_ai = config["assets"]["ai"]
    if approved_ai["status"] != "verified":
        raise ValueError("verified_ai_asset_required")
    asset_hash = approved_ai["sha256"]
    asset_path = Path(config["asset_paths"][asset_hash])
    app = create_dashboard(
        engine,
        token,
        port=port,
        profile=profile,
        catalog=catalog,
        public_discovery_enabled=False,
        assistant_config={
            "storage_root": ROOT / "private/document_library/research",
            "operations_sessions": operations,
            "catalog_reader": catalog_reader,
            "outreach_sessions": outreach,
            "outreach_command": OutreachBridge(ROOT / "private/mvp-8015/campaign_trigger.json"),
            "model_config_path": ROOT / "private/config/workspace_intelligence.json",
            "approved_asset": {
                "path": asset_path,
                "filename": asset_path.name,
                "sha256": asset_hash,
            },
        },
    )
    return app


def main():
    import uvicorn

    listener = socket.socket()
    listener.bind(("127.0.0.1", 8016))
    app = build()
    uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning")).run(
        sockets=[listener]
    )


if __name__ == "__main__":
    main()
