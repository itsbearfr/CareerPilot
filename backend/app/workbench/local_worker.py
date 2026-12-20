"""Optional inventory worker. Refuse any non-disposable database."""

import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.workbench.worker import broker, run


def load():
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if (
        url.database != "careerpilot_test"
        or url.host not in {"127.0.0.1", "inventory-db"}
        or url.query
        or url.drivername != "postgresql+psycopg"
    ):
        raise ValueError("test_database_required")
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as db:
        if (
            db.scalar(
                text(
                    "select shobj_description(oid,'pg_database') from pg_database "
                    "where datname=current_database()"
                )
            )
            != "careerpilot-phase0-disposable"
        ):
            raise ValueError("database_marker_required")
    sessions = sessionmaker(engine)
    return broker(
        lambda key, revision: run(sessions, key, revision), "redis://inventory-broker:6379/0"
    )[0]


if os.getenv("CAREERPILOT_DISPOSABLE_WORKER") == "1":
    application = load()
