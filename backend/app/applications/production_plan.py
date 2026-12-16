"""Reviewable production application ledger bundle; no connection or apply operation."""

import hashlib
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[3]
DATABASE = "careerpilot_applications"
OWNER = "careerpilot_applications_owner"
RUNTIME = "careerpilot_applications_runtime"
TABLES = (
    "applications",
    "application_history",
    "application_attempts",
    "queue_outbox",
    "queue_inbox",
    "campaign_budgets",
    "budget_bindings",
    "budget_reservations",
)
TARGET_GUARD = """DO $$ BEGIN
IF current_database() <> 'careerpilot_applications' THEN
 RAISE EXCEPTION 'wrong_application_database';
END IF;
END $$;
"""
CONTROL_SQL = """BEGIN;
SELECT pg_advisory_xact_lock(hashtextextended('application_execution_migration',0));
CREATE SCHEMA application_execution;
CREATE TABLE application_execution.alembic_version(version_num varchar(32) PRIMARY KEY);
CREATE TABLE application_execution.control (
 id varchar(32) PRIMARY KEY CHECK (id='applications'),
 stopped boolean NOT NULL DEFAULT true,
 generation integer NOT NULL DEFAULT 1,
 legacy_outstanding integer CHECK (legacy_outstanding >= 0),
 legacy_contained boolean NOT NULL DEFAULT false,
 history jsonb NOT NULL DEFAULT '[]'::jsonb
);
ALTER TABLE public.applications ADD CONSTRAINT application_owner_careerpilot
 CHECK (owner = 'careerpilot');
ALTER TABLE public.application_attempts ADD CONSTRAINT attempt_owner_careerpilot
 CHECK (owner = 'careerpilot');
INSERT INTO application_execution.control(id) VALUES ('applications');
INSERT INTO application_execution.alembic_version VALUES ('app_exec_0001');
COMMIT;
"""


def bundle():
    """Generate canonical DDL offline with a placeholder URL; never connect to PostgreSQL."""
    keys = ("DATABASE_URL", "DISCOVERY_API_KEY")
    old = {k: os.environ.get(k) for k in keys}
    output = io.StringIO()
    try:
        os.environ["DATABASE_URL"] = "postgresql+psycopg://offline@127.0.0.1/" + DATABASE
        os.environ["DISCOVERY_API_KEY"] = "offline-generation-only-" + "x" * 32
        with redirect_stdout(output):
            command.upgrade(
                Config(str(ROOT / "alembic.ini"), output_buffer=output), "0004", sql=True
            )
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    mutable = [t for t in TABLES if t not in {"application_history", "queue_inbox"}]
    grants = f"""-- Run as provisioning administrator only after explicit authorization.
REVOKE ALL ON DATABASE {DATABASE} FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {RUNTIME};
GRANT CONNECT ON DATABASE {DATABASE} TO {RUNTIME};
GRANT USAGE ON SCHEMA public, application_execution TO {RUNTIME};
GRANT SELECT, INSERT, UPDATE ON {", ".join("public." + t for t in mutable)} TO {RUNTIME};
GRANT SELECT, INSERT ON public.application_history, public.queue_inbox TO {RUNTIME};
GRANT SELECT, UPDATE ON application_execution.control TO {RUNTIME};
GRANT SELECT ON public.alembic_version, application_execution.alembic_version TO {RUNTIME};
ALTER ROLE {RUNTIME} SET statement_timeout = '15s';
ALTER ROLE {RUNTIME} SET lock_timeout = '5s';
ALTER ROLE {RUNTIME} SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE {RUNTIME} SET search_path = pg_catalog, public;
"""
    return {
        "01_provision.sql": f"""-- INERT REVIEW BUNDLE. Target must be absent; approval required.
-- Supply runtime authentication privately via Windows Credential Manager; never inline secrets.
CREATE ROLE {OWNER} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE ROLE {RUNTIME} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE DATABASE {DATABASE} OWNER {OWNER};
REVOKE ALL ON DATABASE {DATABASE} FROM PUBLIC;
-- Connect ONLY to {DATABASE} as administrator, SET ROLE {OWNER}, then files 02 and 03.
""",
        "02_canonical_0004.sql": TARGET_GUARD + output.getvalue(),
        "03_app_exec_0001.sql": TARGET_GUARD + CONTROL_SQL,
        "04_restricted_access.sql": TARGET_GUARD + grants,
    }


def write_bundle(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    values = bundle()
    hashes = {}
    for name, text in values.items():
        p = destination / name
        p.write_text(text, encoding="utf-8")
        hashes[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    (destination / "manifest.json").write_text(
        json.dumps(
            {
                "target": DATABASE,
                "apply_authorized": False,
                "runtime_login_enabled": False,
                "public_revision": "0004",
                "execution_revision": "app_exec_0001",
                "stop": True,
                "legacy_outstanding": None,
                "legacy_contained": False,
                "runtime_vault": "CareerPilot.ApplicationDatabase.v1",
                "files": hashes,
            },
            indent=2,
        )
        + "\n"
    )
    return hashes
