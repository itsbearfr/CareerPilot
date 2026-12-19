"""Start a separate loopback-only MVP against a dedicated disposable database.

No deployed service changes. No OAuth, scheduler, personal assets or live transports.
"""

import argparse
import json
import os
import secrets
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.dashboard.api import create_dashboard  # noqa: E402
from app.matching.discovery_review import ReviewPackage  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

PRIVATE = ROOT / "private/mvp"
DATABASE = "careerpilot_mvp_test"


def engine_for_mvp(initialize=False):
    url = make_url(dotenv_values(ROOT / ".env")["DATABASE_URL"])
    if url.host not in {"127.0.0.1", "localhost"} or url.drivername != "postgresql+psycopg":
        raise ValueError("local_postgresql_required")
    url = url.set(database=DATABASE)
    if initialize:
        admin = create_engine(
            url.set(database="postgres"),
            isolation_level="AUTOCOMMIT",
            hide_parameters=True,
            connect_args={"connect_timeout": 5},
        )
        with admin.connect() as c:
            if not c.scalar(
                text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": DATABASE}
            ):
                c.execute(text("CREATE DATABASE careerpilot_mvp_test"))
        admin.dispose()
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        os.environ["BROWSER_TEST_DATABASE_URL"] = os.environ["DATABASE_URL"]
        os.environ["DISCOVERY_API_KEY"] = "local-mvp-unused-" + secrets.token_hex(24)
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        command.upgrade(Config(str(ROOT / "browser_alembic.ini")), "head")
    return create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})


def approved_product_inputs():
    """Shared, integrity-checked approved profile projection; no external operations."""
    product_file = ROOT / "private/milestone2_readiness/product_inputs.json"
    product = json.loads(product_file.read_text()) if product_file.exists() else {}
    approved_folder = ROOT / "private/milestone2_readiness/ethereal_review_v3"
    if (approved_folder / "manifest.json").exists():
        from app.applications.domain import digest

        approved = json.loads((approved_folder / "application_package.json").read_text("utf-8"))
        manifest = json.loads((approved_folder / "manifest.json").read_text("utf-8"))
        if digest(approved) != manifest["package_sha256"]:
            raise ValueError("preserved_application_package_integrity_changed")
        # Import answers only; old owner, expired history and approvals are never transferred.
        product["profile"]["approved_form_answers"] = {
            approved["application_url"]: {
                a["field"]: a for a in approved["answers"] if a["confirmed"]
            }
        }
        phone = next(
            (a for a in approved["answers"] if a["field"] == "phone" and a["confirmed"]), None
        )
        if phone:
            product["profile"]["verified_phone"] = phone["value"]
    return product


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--initialize-disposable", action="store_true")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--aurora-connected", action="store_true", help="Local /v2/ with --profiles")
    p.add_argument("--profiles", action="store_true", help="Opt in to local candidate profiles")
    p.add_argument(
        "--production-review",
        action="store_true",
        help="Separately approved existing application ledger at 0005; no migrations or transports",
    )
    p.add_argument("--port", type=int, choices=range(8011, 8021), default=8013)
    p.add_argument("--campaign-config", type=Path)
    p.add_argument(
        "--assistant-workspace",
        action="store_true",
        help="Explicitly activate document/chat workspace on the approved campaign host",
    )
    a = p.parse_args()
    if a.aurora_connected and not a.profiles:
        raise ValueError("connected_aurora_requires_local_profiles")
    if a.profiles and a.production_review:
        raise ValueError("profiles_require_local_simulation")
    if a.campaign_config and not a.production_review:
        raise ValueError("campaign_host_requires_production_ledger")
    os.chdir(ROOT)
    if not a.initialize_disposable and not a.serve:
        print("No changes. Use --initialize-disposable once, then --serve.")
        return 0
    if a.production_review:
        if a.initialize_disposable or not a.serve:
            raise ValueError("production_review_never_initializes_databases")
        runtime_url = os.environ.get("CAREERPILOT_APPLICATION_DATABASE_URL")
        if not runtime_url:
            from app.integrations.google_readonly import secure_vault

            runtime_url = secure_vault().get_password(
                "CareerPilot.ApplicationDatabase.v1", "runtime"
            )
        if not runtime_url:
            raise ValueError("approved_runtime_credential_required")
        parsed = make_url(runtime_url)
        if parsed.database != "careerpilot_applications" or parsed.host not in {
            "127.0.0.1",
            "localhost",
        }:
            raise ValueError("dedicated_application_ledger_required")
        engine = create_engine(parsed, hide_parameters=True, connect_args={"connect_timeout": 5})
    else:
        engine = engine_for_mvp(a.initialize_disposable)
        if a.profiles and a.initialize_disposable:
            from app.profiles.database import upgrade

            upgrade(engine)
    if not a.serve:
        engine.dispose()
        print("Disposable MVP database ready; deployed databases and services untouched.")
        return 0
    # A second isolated listener must not overwrite the existing process's login files.
    listener = socket.socket()
    listener.bind(("127.0.0.1", a.port))
    private = PRIVATE if a.port == 8011 else ROOT / f"private/mvp-{a.port}"
    private.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    (private / "access.json").write_text(json.dumps({"token": token}), encoding="utf-8")
    (private / "OPEN_DASHBOARD.html").write_text(
        '<!doctype html><meta name="referrer" content="no-referrer">'
        "<title>CareerPilot local login</title>"
        + (
            "<p>This private launch link unlocks the authenticated production review service. "
            + (
                "Campaign actions remain subject to current grants and channel STOP controls.</p>"
                if a.campaign_config
                else "External execution remains disabled.</p>"
            )
            if a.production_review
            else "<p>This private launch link unlocks the local simulated workspace.</p>"
        )
        + f'<a href="http://127.0.0.1:{a.port}/#{token}">Open CareerPilot dashboard</a>',
        encoding="utf-8",
    )
    catalog_file = ROOT / "private/milestone2_readiness/catalog_v2.json"
    if not catalog_file.exists():
        catalog_file = ROOT / "private/discovery_pilot_v1/catalog.json"
    catalog = json.loads(catalog_file.read_text()) if catalog_file.exists() else []
    reviews = []
    folder = ROOT / "private/discovery_pilot_v1/review_packages"
    if (folder / "manifest.json").exists():
        for entry in json.loads((folder / "manifest.json").read_text()).values():
            path = (folder / entry["file"]).resolve()
            if path.parent != folder.resolve():
                raise ValueError("private_review_path_invalid")
            package = ReviewPackage.model_validate_json(path.read_text())
            if (
                package.package_hash != package.content_hash()
                or package.package_hash != entry["package_hash"]
            ):
                raise ValueError("private_review_integrity_changed")
            reviews.append(
                {
                    "company": entry["company"],
                    "title": entry["title"],
                    "url": entry["url"],
                    "package": package.model_dump(mode="json"),
                }
            )
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    product = approved_product_inputs()
    campaign_factory = None
    trigger_key = None
    if a.campaign_config:
        from app.campaigns.operational import factory

        campaign_factory = factory(a.campaign_config)
        credential_file = private / "campaign_trigger.json"
        if credential_file.exists():
            trigger_key = json.loads(credential_file.read_text("utf-8"))["key"]
        else:
            trigger_key = secrets.token_urlsafe(40)
            credential_file.write_text(json.dumps({"key": trigger_key}), "utf-8")
    assistant_config = None
    if a.assistant_workspace:
        if not a.campaign_config:
            raise ValueError("approved_campaign_configuration_required")
        from app.assistant.configuration import operator_config

        assistant_config = operator_config(a.campaign_config)
    app = create_dashboard(
        engine,
        token,
        port=a.port,
        catalog=catalog,
        reviews=reviews,
        profile=product.get("profile"),
        history=product.get("history"),
        public_discovery_enabled=True,
        production_review=a.production_review,
        campaign_factory=campaign_factory,
        campaign_trigger_key=trigger_key,
        assistant_config=assistant_config,
        profiles_enabled=a.profiles,
        aurora_enabled=a.aurora_connected,
        aurora_connected=a.aurora_connected,
    )
    if campaign_factory:
        app.state.campaign_status = campaign_factory(app, app.state.sessions).status
    import uvicorn

    print(
        f"Local dashboard: http://127.0.0.1:{a.port} "
        f"— private launch file: {private.relative_to(ROOT)}/OPEN_DASHBOARD.html"
    )
    # Request bodies, cookies and fragment tokens never enter access logs.
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=a.port, access_log=False, log_level="warning")
    )
    try:
        server.run(sockets=[listener])
    finally:
        listener.close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("Local MVP stopped: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None
