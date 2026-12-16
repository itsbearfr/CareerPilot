"""Rehearse 0004/0005 only in a freshly created disposable database; refuse reuse."""

import json
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
NAME = "careerpilot_product_migration_test"


def main():
    url = make_url(dotenv_values(ROOT / ".env")["DATABASE_URL"])
    if url.host not in {"127.0.0.1", "localhost"}:
        raise ValueError("local_database_required")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if c.scalar(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": NAME}):
            raise ValueError("existing_test_database_not_owned_by_this_run")
        c.execute(text("CREATE DATABASE careerpilot_product_migration_test"))
    engine = create_engine(url.set(database=NAME), hide_parameters=True)
    try:
        os.environ["DATABASE_URL"] = url.set(database=NAME).render_as_string(hide_password=False)
        os.environ["DISCOVERY_API_KEY"] = "disposable-migration-test-key-never-for-live-use"
        cfg = Config(str(ROOT / "alembic.ini"))
        command.upgrade(cfg, "0004")
        command.upgrade(cfg, "0005")
        command.downgrade(cfg, "0004")
        command.upgrade(cfg, "0005")
        with engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO inference_records (id,provider,model,prompt_version,task,"
                    "status,created_at,input_tokens,output_tokens,reserved_microusd) VALUES "
                    "('synthetic-migration','fixture','fixture','v1','extract','uncertain',"
                    "now(),0,0,1)"
                )
            )
        try:
            command.downgrade(cfg, "0004")
            raise AssertionError("accounting_history_must_block_downgrade")
        except RuntimeError as e:
            assert str(e) == "restore_backup_or_export_model_accounting_before_downgrade"
        with engine.connect() as c:
            assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
            assert c.scalar(text("SELECT count(*) FROM inference_records")) == 1
        report = {
            "empty_upgrade_downgrade_reupgrade": "passed",
            "accounting_preservation_guard": "passed",
            "production_changes": 0,
            "database": "fresh_disposable_removed_after_verification",
        }
    finally:
        engine.dispose()
        with admin.connect() as c:
            # Only this run's newly created fixed-name database; no FORCE or process kill.
            c.execute(text("DROP DATABASE careerpilot_product_migration_test"))
        admin.dispose()
    (ROOT / "docs/product_migration_verification.json").write_text(
        json.dumps(report, indent=2), "utf-8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
