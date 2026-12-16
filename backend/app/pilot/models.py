"""Independent metadata: never migrate the deployed application to install this pilot."""

from sqlalchemy import JSON, CheckConstraint, Integer, MetaData, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class PilotBase(DeclarativeBase):
    metadata = MetaData(schema="pilot")


class PilotCase(PilotBase):
    __tablename__ = "first_application_pilot"
    __table_args__ = (CheckConstraint("id = 'first-application'", name="ck_pilot_singleton"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSON)


class PilotEvent(PilotBase):
    __tablename__ = "first_application_pilot_events"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, unique=True)
    receipt: Mapped[dict] = mapped_column(JSON)
