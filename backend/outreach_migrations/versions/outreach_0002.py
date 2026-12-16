"""Permit campaign-bound slots while preserving the original single attended pilot."""

import sqlalchemy as sa
from alembic import op

revision = "outreach_0002"
down_revision = "outreach_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_outreach_single_pilot", "operation", schema="outreach_execution")
    op.create_check_constraint(
        "ck_outreach_slot",
        "operation",
        "slot = 'first-outreach' OR slot ~ '^campaign-[a-f0-9]{23}$'",
        schema="outreach_execution",
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM outreach_execution.operation "
            "WHERE slot <> 'first-outreach')"
        )
    ):
        raise RuntimeError("campaign_operations_prevent_downgrade")
    op.drop_constraint("ck_outreach_slot", "operation", schema="outreach_execution")
    op.create_check_constraint(
        "ck_outreach_single_pilot",
        "operation",
        "slot = 'first-outreach'",
        schema="outreach_execution",
    )
