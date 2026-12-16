"""Local test-only extension; the deployed public migration chain stays at 0004."""

import os

from alembic import context
from app.browser import mock_store  # noqa: F401
from app.browser.control import LOCAL_BROWSER_DATABASES, BrowserBase
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["BROWSER_TEST_DATABASE_URL"])
if (
    url.get_backend_name() != "postgresql"
    or url.host not in {"localhost", "127.0.0.1"}
    or url.database not in LOCAL_BROWSER_DATABASES
):
    raise ValueError("isolated_browser_test_database_required")
engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
with engine.connect() as connection:
    if connection.scalar(text("SELECT current_database()")) != url.database:
        raise ValueError("isolated_browser_test_database_required")
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS browser_local"))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=BrowserBase.metadata,
        version_table="alembic_version",
        version_table_schema="browser_local",
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
