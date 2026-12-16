"""Real PostgreSQL tests; never replace these with SQLite as milestone evidence."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.adapters.base import SourceError
from app.adapters.greenhouse import GreenhouseAdapter
from app.main import create_app
from app.models import DiscoveryRun, Job
from app.repositories.jobs import BusySource, JobRepository
from app.services.discovery import discover
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.integration


@pytest.fixture
def database(monkeypatch, settings):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL absent; real PostgreSQL verification pending")
    parsed = make_url(url)
    if parsed.database != "careerpilot_test" or parsed.host not in {"localhost", "127.0.0.1"}:
        pytest.fail("Refusing destructive tests outside local careerpilot_test database")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DISCOVERY_API_KEY", settings.discovery_api_key.get_secret_value())
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE jobs, discovery_runs RESTART IDENTITY"))
    yield engine
    engine.dispose()


def test_migration_api_and_repeat_ingestion(database, settings):
    with TestClient(create_app(settings, engine=database)) as client:
        headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
        assert client.get("/ready").status_code == 200
        first = client.post("/discovery", headers=headers, json={"source_id": "demo-greenhouse"})
        second = client.post("/discovery", headers=headers, json={"source_id": "demo-greenhouse"})
        assert first.status_code == second.status_code == 200
        assert first.json()["inserted"] == 2
        assert second.json()["inserted"] == 0 and second.json()["updated"] == 2
        assert len(client.get("/jobs", headers=headers).json()) == 2
        with database.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(DiscoveryRun)) == 2


def test_upsert_changes_content_preserves_first_seen_and_separates_fixture(
    database, settings, source
):
    with httpx.Client() as client:
        job = GreenhouseAdapter(settings, client).fetch(source).jobs[0]
    sessions = sessionmaker(database)
    with sessions.begin() as session:
        assert JobRepository(session).upsert([job, job]) == (1, 0)
    changed = job.model_copy(update={"title": "Updated", "discovered_at": datetime.now(UTC)})
    with sessions.begin() as session:
        assert JobRepository(session).upsert([changed]) == (0, 1)
        assert JobRepository(session).upsert(
            [changed.model_copy(update={"is_fixture": False})]
        ) == (1, 0)
    with sessions() as session:
        stored = session.scalar(select(Job).where(Job.is_fixture.is_(True)))
        assert stored.title == "Updated"
        assert stored.discovered_at == job.discovered_at
        assert stored.last_seen_at == changed.discovered_at


def test_concurrent_ingestion_cannot_duplicate(database, settings, source):
    with httpx.Client() as client:
        jobs = GreenhouseAdapter(settings, client).fetch(source).jobs
    sessions = sessionmaker(database)

    def write():
        with sessions.begin() as session:
            return JobRepository(session).upsert(jobs)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: write(), range(2)))
    assert sum(result[0] for result in results) == 2
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 2


def test_transaction_rollback(database, settings, source):
    with httpx.Client() as client:
        jobs = GreenhouseAdapter(settings, client).fetch(source).jobs
    sessions = sessionmaker(database)
    with pytest.raises(RuntimeError), sessions.begin() as session:
        JobRepository(session).upsert(jobs)
        raise RuntimeError("simulate aborted ingestion")
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_source_failure_audited_and_lock_released(database, settings, source):
    class FailedAdapter:
        def fetch(self, source):
            raise SourceError("invalid_payload")

    sessions = sessionmaker(database)
    with pytest.raises(SourceError):
        discover(source, FailedAdapter(), sessions, settings)
    with sessions() as session:
        run = session.scalar(select(DiscoveryRun))
        assert run.status == "failed" and run.error_code == "invalid_payload"
    with sessions.begin() as session:
        JobRepository(session).claim(
            "greenhouse:demo:fixture", "demo", datetime.now(UTC), 60, False
        )


def test_board_lock_blocks_competing_run(database):
    sessions = sessionmaker(database)
    with sessions.begin() as first, sessions.begin() as second:
        JobRepository(first).claim("same", "demo", datetime.now(UTC), 60, False)
        with pytest.raises(BusySource):
            JobRepository(second).claim("same", "demo", datetime.now(UTC), 60, False)
