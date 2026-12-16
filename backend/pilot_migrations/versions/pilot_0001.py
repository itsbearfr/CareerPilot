"""One pilot journal, independent of deployed schema 0004."""

import sqlalchemy as sa
from alembic import op

revision = "pilot_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "first_application_pilot",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.CheckConstraint("id = 'first-application'", name="ck_pilot_singleton"),
        schema="pilot",
    )
    op.create_table(
        "first_application_pilot_events",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("receipt", sa.JSON(), nullable=False),
        schema="pilot",
    )


def downgrade():
    raise RuntimeError("pilot_journal_must_be_retained_for_duplicate_prevention")
