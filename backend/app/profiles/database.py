"""Explicit disposable-only expansion. Startup checks the head without migrating."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text


def guard(c):
    url = c.engine.url
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in {"localhost", "127.0.0.1"}
        or url.database not in {"careerpilot_test", "careerpilot_mvp_test"}
        or url.query
    ):
        raise ValueError("disposable_profile_database_required")
    database, owner, purpose, local = c.execute(
        text(
            "SELECT current_database(), current_user = pg_get_userbyid(datdba), "
            "shobj_description(oid, 'pg_database'), inet_server_addr() IN ('127.0.0.1','::1') "
            "FROM pg_database WHERE datname=current_database()"
        )
    ).one()
    if (
        database != url.database
        or not owner
        or not local
        or (database == "careerpilot_test" and purpose != "careerpilot-phase0-disposable")
    ):
        raise ValueError("disposable_profile_owner_required")
    if c.scalars(text("SELECT version_num FROM public.alembic_version")).all() != ["0005"]:
        raise ValueError("public_0005_required")


def upgrade(engine):
    config = Config(str(Path(__file__).resolve().parents[3] / "profiles_alembic.ini"))
    with engine.begin() as c:
        config.attributes["connection"] = c
        command.upgrade(config, "head")


def ready(engine):
    with engine.connect() as c:
        from app.dashboard import personal

        if engine.url.database == personal.NAME:
            personal.target(c)
        else:
            guard(c)
        if not c.scalar(text("SELECT to_regclass('candidate_local.alembic_version')")) or (
            c.scalars(text("SELECT version_num FROM candidate_local.alembic_version")).all()
            != ["candidate_0001"]
        ):
            raise ValueError("explicit_profile_upgrade_required")
