"""Optional disposable operator worker. No user credentials or private document mounts."""

import os
from types import SimpleNamespace

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.dashboard.ownership import OPERATOR, verify_database
from app.workbench import jobs, worker

URL = "redis://inventory-broker:6379/0"


def verify(url):
    if (
        url.database != "careerpilot_test"
        or url.host not in {"127.0.0.1", "inventory-db"}
        or url.query
        or url.username != "phase0_test"
        or url.drivername != "postgresql+psycopg"
    ):
        raise ValueError("test_database_required")


def verify_owner(sessions):
    with sessions() as db:
        verify(db.get_bind().url)
        if not db.scalar(
            text(
                "SELECT current_database()='careerpilot_test' AND current_user='phase0_test' "
                "AND current_user=pg_get_userbyid(datdba) AND "
                "shobj_description(oid,'pg_database')='careerpilot-phase0-disposable' "
                "FROM pg_database WHERE datname=current_database()"
            )
        ):
            raise ValueError("database_marker_required")
        verify_database(db, "operator")


def binding(sessions):
    verify_owner(sessions)
    context = SimpleNamespace(state=SimpleNamespace(principal=OPERATOR, sessions=sessions))
    return worker.broker(
        lambda key, revision: worker.run(sessions, key, revision),
        URL,
        domain=lambda key, revision: jobs.consume(context, key, revision, standalone=True),
    )[0]


def load():
    url = make_url(os.environ["TEST_DATABASE_URL"])
    verify(url)
    from sqlalchemy.pool import NullPool

    engine = create_engine(
        url, hide_parameters=True, poolclass=NullPool, connect_args={"connect_timeout": 4}
    )
    return binding(sessionmaker(engine))


if __name__ == "__main__" and os.getenv("CAREERPILOT_STUDENT_LAB") == "1":
    from app.workbench.process_entry import main

    try:
        main()
    except Exception:
        raise SystemExit("member worker unavailable") from None
elif os.getenv("CAREERPILOT_DISPOSABLE_WORKER") == "1":
    application = load()
