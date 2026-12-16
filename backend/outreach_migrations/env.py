"""Independent migration chain, explicit local dedicated DB only. No default URL."""

import os

from alembic import context
from app.outreach.execution_models import ExecutionBase
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["OUTREACH_DATABASE_URL"])
if (
    url.get_backend_name() != "postgresql"
    or url.host not in {"localhost", "127.0.0.1"}
    or url.database not in {"careerpilot_test", "careerpilot_outreach_pilot"}
):
    raise ValueError("dedicated_outreach_database_required")
engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
with engine.connect() as connection:
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS outreach_execution"))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=ExecutionBase.metadata,
        version_table="alembic_version",
        version_table_schema="outreach_execution",
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
