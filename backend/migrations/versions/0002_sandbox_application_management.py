"""sandbox application management"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # Additive sandbox tables; existing discovery records are not changed.
    op.create_table(
        "applications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("candidate_ref", sa.String(length=100), nullable=False),
        sa.Column("campaign_ref", sa.String(length=100), nullable=False),
        sa.Column("job_key", sa.String(length=200), nullable=False),
        sa.Column("company", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("application_url", sa.Text(), nullable=False),
        sa.Column("url_hash", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("owner", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("package", sa.JSON(), nullable=True),
        sa.Column("approved_hash", sa.String(length=64), nullable=True),
        sa.Column("blockers", sa.JSON(), nullable=False),
        sa.Column("next_action", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("mode = 'sandbox'", name="ck_application_sandbox"),
        sa.CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_application_owner"),
        sa.CheckConstraint(
            "status IN ('discovered','evaluating','eligible','ineligible','needs_information',"
            "'prepared','approved','processing','submitted','blocked','failed',"
            "'needs_verification','assessment','interview','rejected','offer','closed')",
            name="ck_application_status",
        ),
        sa.CheckConstraint("version > 0", name="ck_application_version"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_ref", "job_key", name="uq_application_job"),
        sa.UniqueConstraint("candidate_ref", "url_hash", name="uq_application_url"),
    )
    op.create_table(
        "queue_inbox",
        sa.Column("event_id", sa.String(length=100), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_table(
        "application_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("owner", sa.String(length=16), nullable=False),
        sa.Column("package_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_application_attempts_application_id"),
        "application_attempts",
        ["application_id"],
        unique=False,
    )
    op.create_index(
        "uq_unresolved_attempt",
        "application_attempts",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('processing','uncertain')"),
    )
    op.create_table(
        "application_history",
        sa.Column("event_id", sa.String(length=100), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=16), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        op.f("ix_application_history_application_id"),
        "application_history",
        ["application_id"],
        unique=False,
    )
    op.create_table(
        "queue_outbox",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("delivered", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_queue_outbox_application_id"), "queue_outbox", ["application_id"], unique=False
    )
    # ### end Alembic commands ###


def downgrade():
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index(op.f("ix_queue_outbox_application_id"), table_name="queue_outbox")
    op.drop_table("queue_outbox")
    op.drop_index(op.f("ix_application_history_application_id"), table_name="application_history")
    op.drop_table("application_history")
    op.drop_index(
        "uq_unresolved_attempt",
        table_name="application_attempts",
        postgresql_where=sa.text("status IN ('processing','uncertain')"),
    )
    op.drop_index(op.f("ix_application_attempts_application_id"), table_name="application_attempts")
    op.drop_table("application_attempts")
    op.drop_table("queue_inbox")
    op.drop_table("applications")
    # ### end Alembic commands ###
