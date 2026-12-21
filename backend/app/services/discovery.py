import logging
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from app.adapters.base import JobSource, SourceError
from app.adapters.duplicates import duplicate_reviews
from app.core.config import Settings, SourceConfig
from app.models import DiscoveryRun
from app.repositories.jobs import JobRepository
from app.schemas import DiscoveryResponse

logger = logging.getLogger("careerpilot")


def discover(
    source: SourceConfig,
    adapter: JobSource,
    sessions: sessionmaker,
    settings: Settings,
    *,
    on_result=None,
) -> DiscoveryResponse:
    run_id = str(uuid4())
    started = datetime.now(UTC)
    with sessions.begin() as session:
        repository = JobRepository(session)
        board_identity = ("eu:" if source.region == "eu" else "") + source.board
        repository.claim(
            f"{source.adapter}:{board_identity}:{source.mode}",
            source.id,
            started,
            settings.source_cooldown_seconds,
            source.mode == "live",
        )
        # Source failures are recorded while still holding the per-board lock.
        error = None
        batch = None
        try:
            batch = adapter.fetch(source)
        except SourceError as exc:
            error = exc
        if error:
            counts = {"source_evidence": error.evidence} if error.evidence else {}
        else:
            inserted, updated = repository.upsert(batch.jobs)
            counts = dict(
                received=batch.received, inserted=inserted, updated=updated, skipped=batch.skipped
            )
            if batch.evidence:
                counts["source_evidence"] = batch.evidence
            reviews = duplicate_reviews(session, batch.jobs)
            if reviews or batch.evidence:
                counts["duplicate_reviews"] = reviews
        if on_result is not None:
            on_result(session, run_id, batch, counts, error)
        session.add(
            DiscoveryRun(
                id=run_id,
                source_id=source.id,
                mode=source.mode,
                status="failed" if error else "succeeded",
                started_at=started,
                finished_at=datetime.now(UTC),
                counts=counts,
                error_code=str(error) if error else None,
            )
        )
    logger.info(
        "discovery_finished",
        extra={
            "run_id": run_id,
            "source_id": source.id,
            "status": "failed" if error else "succeeded",
            "counts": {
                k: counts[k] for k in ("received", "inserted", "updated", "skipped") if k in counts
            },
        },
    )
    if error:
        raise error
    return DiscoveryResponse(run_id=run_id, source_id=source.id, mode=source.mode, **counts)
