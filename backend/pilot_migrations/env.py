"""Explicit pilot URL only. Never use DATABASE_URL or the deployed migration chain."""

import os

from alembic import context
from app.pilot.models import PilotBase
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["PILOT_DATABASE_URL"])
if (
    url.get_backend_name() != "postgresql"
    or url.host not in {"localhost", "127.0.0.1"}
    or url.database not in {"careerpilot_test", "careerpilot_first_application_pilot"}
):
    raise ValueError("dedicated_pilot_database_required")
engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
with engine.connect() as connection:
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS pilot"))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=PilotBase.metadata,
        version_table="pilot_alembic_version",
        version_table_schema="pilot",
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
