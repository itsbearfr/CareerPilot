"""Assisted application records in canonical ledger and durable inference accounting.

Prepared for production; apply only to disposable databases without separate approval.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    # Existing local installations may already have the identical planning table.
    op.execute("CREATE SCHEMA IF NOT EXISTS dashboard_local")
    op.execute(
        "CREATE TABLE IF NOT EXISTS dashboard_local.planning_state ("
        "id varchar(30) PRIMARY KEY, version integer NOT NULL, data json NOT NULL)"
    )
    op.drop_constraint("ck_application_sandbox", "applications", type_="check")
    op.create_check_constraint(
        "ck_application_sandbox", "applications", "mode IN ('sandbox','assisted')"
    )
    op.create_table(
        "inference_records",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("prompt_version", sa.String(80), nullable=False),
        sa.Column("task", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("reserved_microusd", sa.Integer(), nullable=False),
        sa.Column("actual_microusd", sa.Integer(), nullable=True),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
    )


def downgrade():
    # Never silently destroy managed history to make a downgrade succeed.
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS(SELECT 1 FROM applications WHERE mode='assisted')")
    ):
        raise RuntimeError("restore_backup_or_export_assisted_records_before_downgrade")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM inference_records)")):
        raise RuntimeError("restore_backup_or_export_model_accounting_before_downgrade")
    op.drop_table("inference_records")
    op.drop_constraint("ck_application_sandbox", "applications", type_="check")
    op.create_check_constraint("ck_application_sandbox", "applications", "mode = 'sandbox'")
