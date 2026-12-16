"""sandbox communications"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    # Additive sandbox communication tables; discovery/application data is unchanged.
    op.create_table(
        "communication_bindings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("account", sa.String(length=320), nullable=False),
        sa.Column("thread_id", sa.String(length=200), nullable=False),
        sa.Column("sender", sa.String(length=320), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("authorization_ref", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account", "thread_id", name="uq_communication_binding"),
    )
    op.create_table(
        "communication_notifications",
        sa.Column("id", sa.String(length=200), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("receipt", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "outreach_campaigns",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("policy", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "recruiter_contacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("company_key", sa.String(length=100), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("opted_out", sa.Boolean(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "outreach",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("campaign_id", sa.String(length=100), nullable=False),
        sa.Column("candidate_ref", sa.String(length=100), nullable=False),
        sa.Column("contact_id", sa.String(length=36), nullable=False),
        sa.Column("company_key", sa.String(length=100), nullable=False),
        sa.Column("owner", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=True),
        sa.Column("approved_hash", sa.String(length=64), nullable=True),
        sa.Column("draft_id", sa.String(length=200), nullable=True),
        sa.Column("message_id", sa.String(length=200), nullable=True),
        sa.Column("thread_id", sa.String(length=200), nullable=True),
        sa.Column("blocker", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_outreach_owner"),
        sa.CheckConstraint(
            "status IN ('contact_discovered','contact_verified','draft_prepared','approved',"
            "'sending','sent','delivery_failed','needs_verification','replied','opted_out','closed')",
            name="ck_outreach_status",
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["outreach_campaigns.id"],
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["recruiter_contacts.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_ref", "company_key", name="uq_outreach_company"),
        sa.UniqueConstraint("candidate_ref", "contact_id", name="uq_outreach_recipient"),
    )
    op.create_table(
        "communication_events",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("outreach_id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_communication_events_outreach_id"),
        "communication_events",
        ["outreach_id"],
        unique=False,
    )
    op.create_table(
        "communication_outbox",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("outreach_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("account", sa.String(length=320), nullable=False),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("local_day", sa.String(length=10), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("receipt", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_communication_outbox_outreach_id"),
        "communication_outbox",
        ["outreach_id"],
        unique=False,
    )
    op.create_index(
        "uq_account_recipient_send",
        "communication_outbox",
        ["account", "recipient"],
        unique=True,
        postgresql_where=sa.text("kind = 'send'"),
    )
    op.create_table(
        "incoming_communications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("account", sa.String(length=320), nullable=False),
        sa.Column("message_id", sa.String(length=200), nullable=False),
        sa.Column("thread_id", sa.String(length=200), nullable=False),
        sa.Column("outreach_id", sa.String(length=36), nullable=True),
        sa.Column("application_id", sa.String(length=36), nullable=True),
        sa.Column("classification", sa.JSON(), nullable=False),
        sa.Column("original", sa.JSON(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account", "message_id", name="uq_incoming_message"),
    )


def downgrade():
    # Drop only this revision's sandbox tables, in dependency order.
    op.drop_table("incoming_communications")
    op.drop_index(
        "uq_account_recipient_send",
        table_name="communication_outbox",
        postgresql_where=sa.text("kind = 'send'"),
    )
    op.drop_index(op.f("ix_communication_outbox_outreach_id"), table_name="communication_outbox")
    op.drop_table("communication_outbox")
    op.drop_index(op.f("ix_communication_events_outreach_id"), table_name="communication_events")
    op.drop_table("communication_events")
    op.drop_table("outreach")
    op.drop_table("recruiter_contacts")
    op.drop_table("outreach_campaigns")
    op.drop_table("communication_notifications")
    op.drop_table("communication_bindings")
