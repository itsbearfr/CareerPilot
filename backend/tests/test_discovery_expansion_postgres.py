from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import httpx
import pytest
import test_postgres
from app.adapters.base import SourceError
from app.adapters.registry import AdapterRegistry
from app.main import create_app
from app.models import DiscoveryRun, Job
from app.repositories.jobs import BusySource, JobRepository
from app.services.discovery import discover
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from test_discovery_expansion import source

database = test_postgres.database
pytestmark = pytest.mark.integration


def batch(settings, provider="lever"):
    with httpx.Client(transport=httpx.MockTransport(Mock(side_effect=AssertionError))) as client:
        return AdapterRegistry(settings, client).fetch(source(provider))


def test_metadata_persisted_and_authenticated_evidence_api(database, settings):
    sessions = sessionmaker(database)
    b = batch(settings)
    adapter = Mock()
    adapter.fetch.return_value = b
    result = discover(source(), adapter, sessions, settings)
    repeated = discover(source(), adapter, sessions, settings)
    assert result.inserted == 1 and repeated.inserted == 0 and repeated.updated == 1
    with sessions() as s:
        run = s.get(DiscoveryRun, result.run_id)
        assert run.counts["source_evidence"]["coverage"] == "complete"
        assert run.counts["source_evidence"]["records"]["synthetic-lever-1"]["compensation"]
        assert s.scalar(select(func.count()).select_from(Job)) == 1
    with TestClient(create_app(settings, engine=database)) as client:
        path = f"/discovery/runs/{result.run_id}/evidence"
        assert client.get(path).status_code == 401
        headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
        response = client.get(path, headers=headers)
        assert response.status_code == 200 and response.json()["evidence"]["coverage"] == "complete"


def test_cross_source_review_never_merges_or_reserves(database, settings):
    sessions = sessionmaker(database)
    lever = batch(settings)
    ashby = batch(settings, "ashby")
    ashby.jobs[0].title = lever.jobs[0].title
    for provider, b in [("lever", lever), ("ashby", ashby)]:
        adapter = Mock()
        adapter.fetch.return_value = b
        result = discover(source(provider), adapter, sessions, settings)
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 2
        reviews = s.get(DiscoveryRun, result.run_id).counts["duplicate_reviews"]
        assert len(reviews) == 1 and reviews[0]["status"] == "manual_review"
        assert reviews[0]["merge_authorized"] is False


def test_concurrent_new_provider_upsert_and_rollback(database, settings):
    sessions = sessionmaker(database)
    jobs = batch(settings).jobs

    def write(_):
        with sessions.begin() as s:
            return JobRepository(s).upsert(jobs)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(write, range(2)))
    assert sum(r[0] for r in results) == 1
    with pytest.raises(RuntimeError), sessions.begin() as s:
        JobRepository(s).upsert([jobs[0].model_copy(update={"external_id": "rollback-test"})])
        raise RuntimeError("synthetic rollback")
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def test_failed_snapshot_preserves_existing_jobs_and_evidence(database, settings):
    sessions = sessionmaker(database)
    good = Mock()
    good.fetch.return_value = batch(settings)
    discover(source(), good, sessions, settings)
    failed = Mock()
    failed.fetch.side_effect = SourceError(
        "source_access_denied", {"coverage": "unknown", "requests": 1}
    )
    with pytest.raises(SourceError):
        discover(source(), failed, sessions, settings)
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 1
        run = s.scalar(select(DiscoveryRun).where(DiscoveryRun.status == "failed"))
        assert run.counts["source_evidence"]["coverage"] == "unknown"


def test_legacy_greenhouse_lock_identity_preserved(database, settings):
    from datetime import UTC, datetime

    from app.core.config import SourceConfig

    sessions = sessionmaker(database)
    configured = SourceConfig(id="legacy", adapter="greenhouse", board="demo", company="Synthetic")
    with sessions.begin() as session:
        JobRepository(session).claim(
            "greenhouse:demo:fixture", "legacy", datetime.now(UTC), 60, False
        )
        with pytest.raises(BusySource):
            discover(configured, Mock(), sessions, settings)
