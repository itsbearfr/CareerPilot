"""Synthetic mock-employer receipts, disposable test database only."""

import sqlalchemy as sa
from alembic import op

revision = "browser_0002"
down_revision = "browser_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mock_receipts",
        sa.Column("attempt_id", sa.String(36), primary_key=True),
        sa.Column("application_id", sa.String(36), nullable=False, unique=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        schema="browser_local",
    )


def downgrade():
    raise RuntimeError(
        "retain_receipts_for_uncertain_reconciliation; dispose_test_database_instead"
    )
