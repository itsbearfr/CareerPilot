"""Only a guarded caller can supply an already-open disposable connection."""

from alembic import context
from app.profiles.database import guard
from app.profiles.schema_v1 import metadata
from sqlalchemy import text

connection = context.config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise ValueError("injected_disposable_connection_required")
guard(connection)
connection.execute(text("CREATE SCHEMA IF NOT EXISTS candidate_local"))
context.configure(
    connection=connection, version_table_schema="candidate_local", target_metadata=metadata
)
with context.begin_transaction():
    context.run_migrations()
