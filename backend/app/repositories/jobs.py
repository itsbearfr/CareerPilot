from datetime import datetime

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import DiscoveryRun, Job
from app.opportunities.identity import provider_key
from app.schemas import NormalizedJob


class BusySource(Exception):
    pass


class CoolingDown(Exception):
    pass


class JobRepository:
    def __init__(self, session: Session):
        self.session = session

    def claim(self, key: str, source_id: str, now: datetime, cooldown: int, live: bool):
        locked = self.session.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": key}
        )
        if not locked:
            raise BusySource()
        if live:
            latest = self.session.scalar(
                select(DiscoveryRun.finished_at)
                .where(DiscoveryRun.source_id == source_id)
                .order_by(DiscoveryRun.finished_at.desc())
                .limit(1)
            )
            if latest and (now - latest).total_seconds() < cooldown:
                raise CoolingDown()

    def upsert(self, jobs: list[NormalizedJob]) -> tuple[int, int]:
        inserted = updated = 0
        # Collapse duplicate IDs within a response. Last observed payload wins.
        unique = {provider_key(j): j for j in jobs}
        for job in unique.values():
            values = job.model_dump(exclude={"source_metadata"})
            values["application_url"] = str(job.application_url)
            values["last_seen_at"] = job.discovered_at
            new_id = self.session.scalar(
                insert(Job)
                .values(**values)
                .on_conflict_do_nothing(constraint="uq_job_identity")
                .returning(Job.id)
            )
            if new_id is not None:
                inserted += 1
            else:
                values.pop("discovered_at")
                self.session.execute(
                    update(Job)
                    .where(
                        Job.source == job.source,
                        Job.board == job.board,
                        Job.external_id == job.external_id,
                        Job.is_fixture == job.is_fixture,
                    )
                    .values(**values)
                )
                updated += 1
        return inserted, updated
