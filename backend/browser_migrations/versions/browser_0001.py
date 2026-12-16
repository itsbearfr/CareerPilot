"""Persistent STOP for disposable local browser workers only."""

import sqlalchemy as sa
from alembic import op

revision = "browser_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "control",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("stopped", sa.Boolean(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.CheckConstraint("id = 'local-browser'", name="ck_browser_singleton"),
        schema="browser_local",
    )


def downgrade():
    raise RuntimeError("retain_stop_and_execution_history; dispose_test_database_instead")
