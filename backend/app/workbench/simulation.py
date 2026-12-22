"""Explicit in-process capability for the disposable student rehearsal only."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import text


@dataclass
class Rehearsal:
    engine: object
    owner: str
    folder: Path
    now: datetime
    sender: str = "student@study.invalid"
    limit: int = 10

    def verify(self, session, owner):
        from app.dashboard.ownership import verify_database

        url = self.engine.url
        if (
            self.engine is not session.get_bind()
            or url.host != "127.0.0.1"
            or url.database != "careerpilot_test"
            or url.query
            or self.owner != owner
            or owner == "operator"
            or not self.sender.endswith(".invalid")
            or not self.folder.name.startswith("ingestion-")
            or self.folder.parent.name != "private"
            or self.folder.resolve() != self.folder
            or Path(session.scalar(text("show data_directory"))).resolve() != self.folder / "data"
            or not session.scalar(
                text(
                    "SELECT current_database()='careerpilot_test' AND current_user='phase0_test' "
                    "AND pg_get_userbyid(datdba)=current_user AND "
                    "shobj_description(oid,'pg_database')='careerpilot-phase0-disposable' "
                    "AND inet_server_addr()='127.0.0.1' FROM pg_database "
                    "WHERE datname=current_database()"
                )
            )
        ):
            raise HTTPException(409, "simulation_unavailable")
        verify_database(session, owner)


def runtime(app, s):
    from app.dashboard.ownership import revalidate

    demo = getattr(app.state, "outreach_rehearsal", None)
    if demo is not None:
        if type(demo) is not Rehearsal:
            raise HTTPException(409, "simulation_unavailable")
        demo.verify(s, revalidate())
    return demo
