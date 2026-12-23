"""Apply the existing revision directories to one explicitly guarded fresh installation."""

from alembic import context
from app.dashboard.personal import CHAINS, require, target
from sqlalchemy import text

config = context.config
connection = config.attributes.get("connection")
chain = config.attributes.get("chain")
require(
    chain in CHAINS
    and connection is not None
    and connection.in_transaction()
    and not context.is_offline_mode()
)
target(connection)
schema, table, _ = CHAINS[chain]
if schema != "public":
    connection.execute(text(f'CREATE SCHEMA "{schema}"'))
context.configure(connection=connection, version_table=table, version_table_schema=schema)
with context.begin_transaction():
    context.run_migrations()
