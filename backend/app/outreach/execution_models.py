"""Separate metadata; never added to the deployed 0004 migration chain implicitly."""

from sqlalchemy import JSON, Boolean, CheckConstraint, Integer, MetaData, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class ExecutionBase(DeclarativeBase):
    metadata = MetaData(schema="outreach_execution")


class Control(ExecutionBase):
    __tablename__ = "control"
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    epoch: Mapped[int] = mapped_column(Integer, default=0)
    stopped: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSON)


class Operation(ExecutionBase):
    __tablename__ = "operation"
    __table_args__ = (
        CheckConstraint(
            "slot = 'first-outreach' OR slot ~ '^campaign-[a-f0-9]{23}$'", name="ck_outreach_slot"
        ),
    )
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    slot: Mapped[str] = mapped_column(String(32), unique=True, default="first-outreach")
    account: Mapped[str] = mapped_column(String(64), index=True)
    contact_key: Mapped[str] = mapped_column(String(64), unique=True)
    company_key: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSON)


class Legacy(ExecutionBase):
    __tablename__ = "legacy"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    account: Mapped[str] = mapped_column(String(64), index=True)
    data: Mapped[dict] = mapped_column(JSON)


class Audit(ExecutionBase):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account: Mapped[str] = mapped_column(String(64), index=True)
    operation_id: Mapped[str | None] = mapped_column(String(128))
    data: Mapped[dict] = mapped_column(JSON)
