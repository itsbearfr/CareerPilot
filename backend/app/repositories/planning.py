"""Existing single-operator planning repository; schema, lock and defaults unchanged."""

from sqlalchemy import JSON, Integer, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class ProductBase(DeclarativeBase):
    pass


class PlanningState(ProductBase):
    __tablename__ = "planning_state"
    __table_args__ = {"schema": "dashboard_local"}
    id: Mapped[str] = mapped_column(String(30), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


def initialize(engine):
    if engine.url.database not in {"careerpilot_test", "careerpilot_mvp_test"}:
        raise ValueError("disposable_product_database_required")
    with engine.begin() as c:
        if c.scalar(text("select current_database()")) != engine.url.database:
            raise ValueError("product_database_mismatch")
        c.execute(text("CREATE SCHEMA IF NOT EXISTS dashboard_local"))
        ProductBase.metadata.create_all(c)


def state(session):
    session.execute(text("SELECT pg_advisory_xact_lock(710051229)"))
    row = session.get(PlanningState, "operator")
    if row is None:
        row = PlanningState(
            id="operator",
            version=1,
            data={
                "saved": [],
                "dismissed": [],
                "packages": [],
                "preferences": {},
                "preference_versions": [],
                "events": [],
                "planning_stopped": True,
                "last_run": None,
            },
        )
        session.add(row)
        session.flush()
    return row
