"""Persistent local-worker fencing; never loads a deployed database URL."""

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Integer, String, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.applications.domain import ApplicationError

LOCAL_BROWSER_DATABASES = {"careerpilot_test", "careerpilot_mvp_test"}


class BrowserBase(DeclarativeBase):
    pass


class BrowserControl(BrowserBase):
    __tablename__ = "control"
    __table_args__ = (
        CheckConstraint("id = 'local-browser'", name="ck_browser_singleton"),
        {"schema": "browser_local"},
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    stopped: Mapped[bool] = mapped_column(Boolean, default=True)
    generation: Mapped[int] = mapped_column(Integer, default=1)
    history: Mapped[list] = mapped_column(JSON)


def isolated(session):
    url = session.get_bind().url
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in {"localhost", "127.0.0.1"}
        or url.database not in LOCAL_BROWSER_DATABASES
    ):
        raise ApplicationError("isolated_browser_test_database_required")
    if session.scalar(text("SELECT current_database()")) != url.database:
        raise ApplicationError("isolated_browser_test_database_required")


def control(session):
    isolated(session)
    # All browser locks follow control -> outbox -> application -> budget order.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('local-browser-control',0))")
    )
    row = session.scalar(select(BrowserControl).with_for_update())
    if row is None:
        row = BrowserControl(id="local-browser", stopped=True, generation=1, history=[])
        session.add(row)
        session.flush()
    return row


def set_stop(session, stopped, expected_generation, *, reason, now=None):
    if type(stopped) is not bool or reason not in {"operator_stop", "local_test_resume"}:
        raise ApplicationError("invalid_browser_control")
    row = control(session)
    if row.generation != expected_generation:
        raise ApplicationError("browser_control_version_conflict")
    if row.stopped != stopped:
        row.generation += 1
        row.stopped = stopped
        row.history = [
            *row.history,
            {
                "stopped": stopped,
                "generation": row.generation,
                "reason": reason,
                "at": (now or datetime.now(UTC)).isoformat(),
            },
        ]
    session.flush()
    return {"stopped": row.stopped, "generation": row.generation}
