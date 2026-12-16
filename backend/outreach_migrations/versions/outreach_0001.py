"""Controlled outreach ledger. Independent of development schema 0004."""

import sqlalchemy as sa
from alembic import op

revision = "outreach_0001"
down_revision = None
branch_labels = None
depends_on = None
SCHEMA = "outreach_execution"


def upgrade():
    op.create_table(
        "control",
        sa.Column("account", sa.String(64), primary_key=True),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("stopped", sa.Boolean(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "operation",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("slot", sa.String(32), nullable=False, unique=True),
        sa.Column("account", sa.String(64), nullable=False),
        sa.Column("contact_key", sa.String(64), nullable=False, unique=True),
        sa.Column("company_key", sa.String(64), nullable=False, unique=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.CheckConstraint("slot = 'first-outreach'", name="ck_outreach_single_pilot"),
        schema=SCHEMA,
    )
    op.create_table(
        "legacy",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("provider_key", sa.String(64), unique=True),
        sa.Column("account", sa.String(64), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "audit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account", sa.String(64), nullable=False),
        sa.Column("operation_id", sa.String(128)),
        sa.Column("data", sa.JSON(), nullable=False),
        schema=SCHEMA,
    )
    for table in ["operation", "legacy", "audit"]:
        op.create_index(f"ix_outreach_execution_{table}_account", table, ["account"], schema=SCHEMA)


def downgrade():
    raise RuntimeError("retain_outreach_history_and_uncertain_reservations")
