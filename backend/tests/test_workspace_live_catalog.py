"""Live catalog refresh is a read-only projection, never a second discovery worker."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

from app.applications.domain import digest
from app.assistant.catalog import LiveCatalog
from app.dashboard.discovery import evaluation_key
from app.dashboard.product import initialize, state
from app.models import Job
from app.repositories.jobs import JobRepository
from app.schemas import NormalizedJob
from sqlalchemy import text
from test_application_postgres import db  # noqa: F401


def listing(key="one", **changes):
    return NormalizedJob(
        source="lever",
        board="fixture",
        external_id=key,
        company="Fictional",
        title="AI Intern",
        description="Python preferred",
        location="India",
        application_url=f"https://jobs.lever.co/fixture/{key}",
        is_fixture=False,
        discovered_at=datetime.now(UTC),
        **changes,
    )


def test_refresh_sees_new_jobs_excludes_fixtures_and_does_not_charge(db, tmp_path):  # noqa: F811
    initialize(db.kw["bind"])
    with db.begin() as s:
        s.execute(text("TRUNCATE jobs"))
        JobRepository(s).upsert([listing()])
        before = s.execute(text("SELECT count(*) FROM budget_reservations")).scalar()
    clock = [0]
    reader = LiveCatalog(db, {}, clock=lambda: clock[0], ttl=30)
    first, status = reader.snapshot()
    assert len(first) == 1 and status["read_only"] and first[0]["evaluation_pending"]
    with db.begin() as s:
        synthetic = listing("hidden").model_copy(update={"is_fixture": True})
        JobRepository(s).upsert([listing("two"), synthetic])
    assert len(reader.snapshot()[0]) == 1
    clock[0] = 31
    assert len(reader.snapshot()[0]) == 2
    with db() as s:
        assert before == s.execute(text("SELECT count(*) FROM budget_reservations")).scalar()
    # A failed DB read preserves the previous snapshot and clearly marks it stale.
    reader.read = lambda: (_ for _ in ()).throw(ConnectionError())
    clock[0] = 62
    rows, status = reader.snapshot()
    assert len(rows) == 2 and status["state"] == "unavailable" and status["retained_snapshot"]


def test_matching_cache_requires_unchanged_requirements_and_profile(db, tmp_path):  # noqa: F811
    initialize(db.kw["bind"])
    job = listing()
    raw = job.model_dump(mode="json")
    cache = [{**raw, "evaluation_cache_key": evaluation_key(raw, {}), "matching": [{"score": 80}]}]
    path = tmp_path / "projection.json"
    path.write_text(json.dumps(cache))
    with db.begin() as s:
        s.execute(text("TRUNCATE jobs"))
        JobRepository(s).upsert([job])
    reader = LiveCatalog(db, {}, path, ttl=0)
    row = reader.snapshot()[0][0]
    assert not row["evaluation_pending"] and row["matching"] == [{"score": 80}]
    with db.begin() as s:
        changed = s.query(Job).first()
        changed.description = "Java mandatory; Python not sufficient"
        changed.last_seen_at += timedelta(seconds=1)
    row = reader.snapshot()[0][0]
    assert row["evaluation_pending"] and "matching" not in row
    assert LiveCatalog(db, {"changed": True}, path).snapshot()[0][0]["evaluation_pending"]


def test_exact_url_dedup_keeps_latest_without_altering_provider_records(db):  # noqa: F811
    initialize(db.kw["bind"])
    a = listing()
    b = listing("two").model_copy(update={"application_url": a.application_url})
    with db.begin() as s:
        s.execute(text("TRUNCATE jobs"))
        JobRepository(s).upsert([a, b])
    reader = LiveCatalog(db, {})
    assert len(reader.snapshot()[0]) == 1
    with db() as s:
        assert s.query(Job).count() == 2


def test_provider_timestamp_offset_uses_exact_retained_source_hash(db, tmp_path):  # noqa: F811
    initialize(db.kw["bind"])
    job = listing(published_at=datetime.fromisoformat("2026-12-01T09:00:00-08:00"))
    raw = job.model_dump(mode="json")
    projection = {**raw, "evaluation_cache_key": evaluation_key(raw, {}), "matching": ["saved"]}
    overlay = tmp_path / "catalog.json"
    overlay.write_text(json.dumps([projection]))
    rid = "12345678-1234-1234-1234-123456789abc"
    folder = tmp_path / rid
    folder.mkdir()
    (folder / "journal.json").write_text(json.dumps({"results": [{"jobs": [raw]}]}))
    with db.begin() as s:
        s.execute(text("TRUNCATE jobs"))
        JobRepository(s).upsert([job])
        row = state(s)
        row.data = {**row.data, "discovery_report": {"id": rid}}
    assert LiveCatalog(db, {}, overlay).snapshot()[0][0]["matching"] == ["saved"]
    with db.begin() as s:
        s.query(Job).first().description = "Changed mandatory requirements"
    assert "matching" not in LiveCatalog(db, {}, overlay).snapshot()[0][0]


def test_legacy_cache_preserves_facts(db, tmp_path):  # noqa: F811
    initialize(db.kw["bind"])
    profile = {"availability": {"summer": {"status": "verified", "value": "May"}}}
    legacy = deepcopy(profile)
    legacy["availability"]["summer"]["evidence"] = [
        {
            "document_id": "approved-local-profile-projection",
            "snapshot_sha256": digest(profile),
            "quote": json.dumps("May"),
        }
    ]
    job = listing()
    raw = job.model_dump(mode="json")
    path = tmp_path / "catalog.json"
    path.write_text(
        json.dumps(
            [{**raw, "evaluation_cache_key": evaluation_key(raw, legacy), "matching": ["saved"]}]
        )
    )
    with db.begin() as s:
        s.execute(text("TRUNCATE jobs"))
        JobRepository(s).upsert([job])
    assert LiveCatalog(db, profile, path).snapshot()[0][0]["matching"] == ["saved"]
    assert "evidence" not in profile["availability"]["summer"]
    profile["availability"]["summer"]["value"] = "June"
    assert "matching" not in LiveCatalog(db, profile, path).snapshot()[0][0]
