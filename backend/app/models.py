from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CampaignBudget(Base):
    __tablename__ = "campaign_budgets"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict] = mapped_column(JSON)
    history: Mapped[list] = mapped_column(JSON)


class BudgetBinding(Base):
    __tablename__ = "budget_bindings"
    campaign_ref: Mapped[str] = mapped_column(String(100), primary_key=True)
    budget_id: Mapped[str] = mapped_column(ForeignKey("campaign_budgets.id"))


class BudgetReservation(Base):
    __tablename__ = "budget_reservations"
    __table_args__ = (
        UniqueConstraint("budget_id", "kind", "work_key", name="uq_budget_work"),
        CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_budget_owner"),
        CheckConstraint(
            "status IN ('pending','uncertain','confirmed','failed','released')",
            name="ck_budget_status",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    budget_id: Mapped[str] = mapped_column(ForeignKey("campaign_budgets.id"))
    kind: Mapped[str] = mapped_column(String(32))
    work_key: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(16))
    local_day: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_day: Mapped[str | None] = mapped_column(String(10))
    history: Mapped[list] = mapped_column(JSON)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("source", "board", "external_id", "is_fixture", name="uq_job_identity"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    board: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(100))
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    work_mode: Mapped[str | None] = mapped_column(String(32))
    internship_duration: Mapped[str | None] = mapped_column(Text)
    application_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    application_url: Mapped[str] = mapped_column(Text)
    is_fixture: Mapped[bool] = mapped_column(Boolean)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DiscoveryRun(Base):
    __tablename__ = "discovery_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    counts: Mapped[dict] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(64))


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_ref", "job_key", name="uq_application_job"),
        UniqueConstraint("candidate_ref", "url_hash", name="uq_application_url"),
        CheckConstraint("mode IN ('sandbox','assisted')", name="ck_application_sandbox"),
        CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_application_owner"),
        CheckConstraint("version > 0", name="ck_application_version"),
        CheckConstraint(
            "status IN ('discovered','evaluating','eligible','ineligible',"
            "'needs_information','prepared','approved','processing','submitted',"
            "'blocked','failed','needs_verification','assessment','interview',"
            "'rejected','offer','closed')",
            name="ck_application_status",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    candidate_ref: Mapped[str] = mapped_column(String(100))
    campaign_ref: Mapped[str] = mapped_column(String(100))
    job_key: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(500))
    application_url: Mapped[str] = mapped_column(Text)
    url_hash: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(16), default="sandbox")
    owner: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    package: Mapped[dict | None] = mapped_column(JSON)
    approved_hash: Mapped[str | None] = mapped_column(String(64))
    blockers: Mapped[list] = mapped_column(JSON, default=list)
    next_action: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApplicationHistory(Base):
    __tablename__ = "application_history"
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(32))
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSON)


class InferenceRecord(Base):
    __tablename__ = "inference_records"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(160))
    prompt_version: Mapped[str] = mapped_column(String(80))
    task: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    reserved_microusd: Mapped[int] = mapped_column(Integer)
    actual_microusd: Mapped[int | None] = mapped_column(Integer)
    output: Mapped[dict | None] = mapped_column(JSON)
    latency_ms: Mapped[int | None] = mapped_column(Integer)


class ApplicationAttempt(Base):
    __tablename__ = "application_attempts"
    __table_args__ = (
        Index(
            "uq_unresolved_attempt",
            "application_id",
            unique=True,
            postgresql_where=text("status IN ('processing','uncertain')"),
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    owner: Mapped[str] = mapped_column(String(16))
    package_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(100))
    evidence: Mapped[dict | None] = mapped_column(JSON)


class QueueOutbox(Base):
    __tablename__ = "queue_outbox"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(100))


class QueueInbox(Base):
    __tablename__ = "queue_inbox"
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecruiterContact(Base):
    __tablename__ = "recruiter_contacts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    company_key: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSON)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OutreachCampaign(Base):
    __tablename__ = "outreach_campaigns"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    policy: Mapped[dict] = mapped_column(JSON)


class Outreach(Base):
    __tablename__ = "outreach"
    __table_args__ = (
        UniqueConstraint("candidate_ref", "contact_id", name="uq_outreach_recipient"),
        UniqueConstraint("candidate_ref", "company_key", name="uq_outreach_company"),
        CheckConstraint("owner IN ('bear','careerpilot','manual')", name="ck_outreach_owner"),
        CheckConstraint(
            "status IN ('contact_discovered','contact_verified','draft_prepared',"
            "'approved','sending','sent','delivery_failed','needs_verification',"
            "'replied','opted_out','closed')",
            name="ck_outreach_status",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("outreach_campaigns.id"))
    candidate_ref: Mapped[str] = mapped_column(String(100))
    contact_id: Mapped[str] = mapped_column(ForeignKey("recruiter_contacts.id"))
    company_key: Mapped[str] = mapped_column(String(100))
    owner: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[dict | None] = mapped_column(JSON)
    approved_hash: Mapped[str | None] = mapped_column(String(64))
    draft_id: Mapped[str | None] = mapped_column(String(200))
    message_id: Mapped[str | None] = mapped_column(String(200))
    thread_id: Mapped[str | None] = mapped_column(String(200))
    blocker: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommunicationEvent(Base):
    __tablename__ = "communication_events"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    outreach_id: Mapped[str] = mapped_column(ForeignKey("outreach.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommunicationOutbox(Base):
    __tablename__ = "communication_outbox"
    __table_args__ = (
        Index(
            "uq_account_recipient_send",
            "account",
            "recipient",
            unique=True,
            postgresql_where=text("kind = 'send'"),
        ),
    )
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    outreach_id: Mapped[str] = mapped_column(ForeignKey("outreach.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    account: Mapped[str] = mapped_column(String(320))
    recipient: Mapped[str] = mapped_column(String(320))
    local_day: Mapped[str] = mapped_column(String(10))
    payload: Mapped[dict] = mapped_column(JSON)
    receipt: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IncomingCommunication(Base):
    __tablename__ = "incoming_communications"
    __table_args__ = (UniqueConstraint("account", "message_id", name="uq_incoming_message"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account: Mapped[str] = mapped_column(String(320))
    message_id: Mapped[str] = mapped_column(String(200))
    thread_id: Mapped[str] = mapped_column(String(200))
    outreach_id: Mapped[str | None] = mapped_column(ForeignKey("outreach.id"))
    # Validated against Application by the service; separate lifecycle from submission history.
    application_id: Mapped[str | None] = mapped_column(String(36))
    classification: Mapped[dict] = mapped_column(JSON)
    original: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommunicationBinding(Base):
    __tablename__ = "communication_bindings"
    __table_args__ = (UniqueConstraint("account", "thread_id", name="uq_communication_binding"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account: Mapped[str] = mapped_column(String(320))
    thread_id: Mapped[str] = mapped_column(String(200))
    sender: Mapped[str] = mapped_column(String(320))
    application_id: Mapped[str] = mapped_column(String(36))
    authorization_ref: Mapped[str] = mapped_column(String(100))


class CommunicationNotification(Base):
    __tablename__ = "communication_notifications"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    receipt: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
