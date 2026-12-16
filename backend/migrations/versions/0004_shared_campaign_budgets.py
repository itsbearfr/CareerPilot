"""Proposed shared budgets, exercised only in isolated integration/test databases."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "campaign_budgets",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("history", sa.JSON(), nullable=False),
    )
    op.create_table(
        "budget_bindings",
        sa.Column("campaign_ref", sa.String(100), primary_key=True),
        sa.Column(
            "budget_id", sa.String(100), sa.ForeignKey("campaign_budgets.id"), nullable=False
        ),
    )
    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "budget_id", sa.String(100), sa.ForeignKey("campaign_budgets.id"), nullable=False
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("work_key", sa.String(200), nullable=False),
        sa.Column("owner", sa.String(16), nullable=False),
        sa.Column("local_day", sa.String(10), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_day", sa.String(10), nullable=True),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.UniqueConstraint("budget_id", "kind", "work_key", name="uq_budget_work"),
        sa.CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_budget_owner"),
        sa.CheckConstraint(
            "status IN ('pending','uncertain','confirmed','failed','released')",
            name="ck_budget_status",
        ),
    )


def downgrade():
    op.drop_table("budget_reservations")
    op.drop_table("budget_bindings")
    op.drop_table("campaign_budgets")
