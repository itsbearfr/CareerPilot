from datetime import datetime
from itertools import islice

from sqlalchemy import bindparam, column, func, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.orm import Session

from app.models import DiscoveryRun, Job
from app.opportunities.identity import provider_key
from app.schemas import NormalizedJob

WRITE_BATCH = 256
IDENTITY = ("source", "board", "external_id", "is_fixture")


def payload(job):
    values = job.model_dump(exclude={"source_metadata"})
    values["application_url"] = str(job.application_url)
    values["last_seen_at"] = job.discovered_at
    return values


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
        # Collapse the entire response before slicing. Replacing a value retains its
        # first position, which also preserves the order of generated IDs.
        unique = {provider_key(job): job for job in jobs}
        if not unique:
            return 0, 0

        # Core executemany avoids the ORM's per-null-column INSERT grouping.
        # Flush pending ORM changes first, as in the original ORM DML path.
        self.session.flush()
        table = Job.__table__
        statement = (
            insert(table)
            .on_conflict_do_nothing(constraint="uq_job_identity")
            .returning(*(table.c[name] for name in IDENTITY))
        )
        inserted = 0
        keys = iter(unique)
        while chunk := list(islice(keys, WRITE_BATCH)):
            rows = [payload(unique[k]) for k in chunk]
            created = set(
                self.session.execute(
                    statement,
                    rows,
                    execution_options={
                        "ingestion_path": "insert",
                        "ingestion_rows": len(rows),
                    },
                ).tuples()
            )
            inserted += len(created)
            conflicts = [row for key, row in zip(chunk, rows, strict=True) if key not in created]
            if conflicts:
                self._update_existing(conflicts)
        return inserted, len(unique) - inserted

    def _update_existing(self, rows):
        # Separate statement so READ COMMITTED can see a competing insert that
        # won the unique constraint. Only observed conflicts are updated.
        columns = [c for c in Job.__table__.columns if c.name not in {"id", "discovered_at"}]
        incoming = (
            func.unnest(*(bindparam("batch_" + c.name, type_=ARRAY(c.type)) for c in columns))
            .table_valued(*(column(c.name, c.type) for c in columns))
            .render_derived(name="incoming")
        )
        statement = (
            update(Job)
            .where(*(getattr(Job, name) == incoming.c[name] for name in IDENTITY))
            .values({c.name: incoming.c[c.name] for c in columns if c.name not in IDENTITY})
            .execution_options(
                synchronize_session=False, ingestion_path="update", ingestion_rows=len(rows)
            )
        )
        params = {"batch_" + c.name: [row[c.name] for row in rows] for c in columns}
        if self.session.identity_map:
            # Refresh retained instances without SELECTs or expiring unrelated history.
            statement = statement.returning(Job).execution_options(populate_existing=True)
            self.session.scalars(statement, params).all()
        else:
            self.session.execute(statement, params)
