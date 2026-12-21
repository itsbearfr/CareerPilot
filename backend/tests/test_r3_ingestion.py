"""Reference contracts for the real local discovery transaction and job repository."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from unittest.mock import Mock

import pytest
from app.adapters.base import FetchResult, SourceError
from app.adapters.duplicates import duplicate_reviews
from app.core.config import SourceConfig
from app.models import DiscoveryRun, Job
from app.opportunities.identity import identify, provider_key
from app.repositories.jobs import BusySource, CoolingDown, JobRepository
from app.schemas import NormalizedJob
from app.services.discovery import discover
from sqlalchemy import func, select
from sqlalchemy.exc import DataError
from sqlalchemy.orm import sessionmaker
from test_postgres import database  # noqa: F401

pytestmark = pytest.mark.integration
NOW = datetime(2026, 1, 1, tzinfo=UTC)
NEXT = NOW + timedelta(days=1)


def job(i=0, **changes):
    data = dict(
        board="lab",
        external_id=str(i),
        title="A-B",
        company=f"Lab {i}",
        application_url=f"https://example.invalid/{i}",
        is_fixture=True,
        discovered_at=NOW,
        description="original",
        published_at=NOW,
        application_deadline=NEXT,
        internship_duration="12 weeks",
        location="remote",
        work_mode="remote",
    )
    return NormalizedJob(**{**data, **changes})


def source(board="lab"):
    return SourceConfig(id="test-" + board, board=board, company="Lab", adapter="greenhouse")


def adapter(rows, evidence=None):
    a = Mock()
    a.fetch.return_value = FetchResult(rows, len(rows) + 2, 2, evidence or {})
    return a


@pytest.fixture
def sessions(database):  # noqa: F811
    return sessionmaker(database)


@pytest.mark.parametrize("count", [0, 1, 255, 256, 257, 513])
def test_full_observation_order_and_run(sessions, settings, count):
    rows = [job(i) for i in range(count)]
    expected = [j.model_dump() for j in rows]
    a = adapter(rows)
    first = discover(source(), a, sessions, settings)
    again = discover(source(), a, sessions, settings)
    assert (first.inserted, first.updated, again.inserted, again.updated) == (count, 0, 0, count)
    assert expected == [j.model_dump() for j in rows]
    with sessions() as s:
        assert list(s.scalars(select(Job.external_id).order_by(Job.id))) == [
            str(i) for i in range(count)
        ]
        for response in (first, again):
            saved = s.get(DiscoveryRun, response.run_id)
            assert saved.status == "succeeded" and saved.finished_at >= saved.started_at
            assert saved.counts == dict(
                received=count + 2, inserted=response.inserted, updated=response.updated, skipped=2
            )


def test_mixed_last_payload_first_position_and_loaded_objects(sessions, settings):
    with sessions.begin() as s:
        JobRepository(s).upsert([job()])
        old = s.scalar(select(Job))
        identity = identify(dict(old.__dict__))
        changed = job(
            title="Edited",
            discovered_at=NEXT,
            location=None,
            description=None,
            work_mode=None,
            internship_duration=None,
            application_deadline=None,
            published_at=None,
        )
        assert JobRepository(s).upsert([changed]) == (0, 1)
        assert old is s.scalar(select(Job))
        assert old.discovered_at == NOW and old.last_seen_at == NEXT and old.title == "Edited"
        assert all(
            getattr(old, k) is None
            for k in (
                "description",
                "location",
                "application_deadline",
                "published_at",
                "work_mode",
                "internship_duration",
            )
        )
        assert identify(dict(old.__dict__)).aliases == identity.aliases
    rows = [job(i) for i in range(520)]
    rows.extend(
        [job(1, title="Final", discovered_at=NEXT), job(0, title="Last", discovered_at=NEXT)]
    )
    evidence = {"coverage": "partial", "records": {"1": {"source": "fixture"}}}
    result = discover(source(), adapter(rows, evidence), sessions, settings)
    assert (result.received, result.inserted, result.updated, result.skipped) == (524, 519, 1, 2)
    with sessions() as s:
        saved = s.get(DiscoveryRun, result.run_id)
        assert saved.counts == dict(
            received=524,
            inserted=519,
            updated=1,
            skipped=2,
            source_evidence=evidence,
            duplicate_reviews=[],
        )
        a, b = s.scalars(select(Job).order_by(Job.id).limit(2))
        assert (a.title, a.discovered_at, a.last_seen_at) == ("Last", NOW, NEXT)
        assert (b.title, b.discovered_at, b.last_seen_at) == ("Final", NEXT, NEXT)
        assert identify(dict(a.__dict__)).aliases == identity.aliases


def test_identity_boundaries(sessions):
    jobs = [
        job(),
        job(board="other"),
        job(is_fixture=False),
        job(source="lever"),
        job(source="lever", board="eu:lab"),
    ]
    with sessions.begin() as s:
        repo = JobRepository(s)
        assert repo.upsert(jobs) == (5, 0)
        assert repo.upsert(list(reversed(jobs))) == (0, 5)
        assert [provider_key(row) for row in s.scalars(select(Job).order_by(Job.id))] == [
            provider_key(row) for row in jobs
        ]


def manual(external, other):
    return dict(
        external_id=external,
        other_job_id=other,
        status="manual_review",
        reason="same_company_title",
        merge_authorized=False,
    )


def test_independent_caps_exclusions_and_input_order(sessions, settings):
    # Excluded rows precede eligible candidates. The 201st matching title cannot enter.
    noise = [job(f"x{i}", company="LAB", board="other") for i in range(205)]
    noise += [job("private", source="lever", company="LAB", is_fixture=False)]
    candidates = [
        job(f"a{i}", source="lever", company="Lab", title="A B" if i in (0, 199, 200) else "Other")
        for i in range(201)
    ]
    candidates += [
        job(f"b{i}", source="ashby", company="Beta", title="A B" if i == 199 else "Other")
        for i in range(200)
    ]
    with sessions.begin() as s:
        JobRepository(s).upsert(noise + candidates)
        ids = dict(s.execute(select(Job.external_id, Job.id)).all())
    rows = [
        job("a", company="lab"),
        job("b", company="BETA"),
        job("a", company="LAB", title="a / b"),
    ]
    first = [
        {"external_id": "a", "status": "coverage_incomplete"},
        manual("a", ids["a0"]),
        manual("a", ids["a199"]),
    ]
    expected = first + [manual("b", ids["b199"])] + first
    for _ in range(2):
        result = discover(source(), adapter(rows), sessions, settings)
        with sessions() as s:
            assert s.get(DiscoveryRun, result.run_id).counts["duplicate_reviews"] == expected
            assert duplicate_reviews(s, rows) == expected
            assert (
                s.scalar(select(func.count()).select_from(Job)) == len(noise) + len(candidates) + 2
            )


def test_failure_in_later_rows_rolls_back_everything(sessions, settings):
    discover(source(), adapter([job()]), sessions, settings)
    rows = [job(i, title="changed") for i in range(520)]
    rows.append(job("x" * 101))
    with pytest.raises(DataError):
        discover(source(), adapter(rows), sessions, settings)
    with sessions() as s:
        assert s.scalars(select(Job)).one().title == "A-B"
        assert s.scalars(select(DiscoveryRun)).one().counts["inserted"] == 1
    result = discover(source(), adapter(rows[:-1]), sessions, settings)
    assert (result.inserted, result.updated) == (519, 1)


def test_failed_source_evidence_and_cooldown(sessions, settings):
    a = Mock()
    a.fetch.side_effect = SourceError("source_access_denied", {"coverage": "unknown"})
    with pytest.raises(SourceError):
        discover(source(), a, sessions, settings)
    with sessions.begin() as s:
        run = s.scalars(select(DiscoveryRun)).one()
        assert (run.status, run.counts, run.error_code) == (
            "failed",
            {"source_evidence": {"coverage": "unknown"}},
            "source_access_denied",
        )
        with pytest.raises(CoolingDown):
            JobRepository(s).claim("same", source().id, run.finished_at, 60, True)


def test_same_board_excludes_and_other_board_progresses(sessions, settings):
    started, release = Event(), Event()

    def pause(_):
        started.set()
        assert release.wait(30)
        return FetchResult([job()], 1, 0)

    a = Mock()
    a.fetch.side_effect = pause
    with ThreadPoolExecutor(1) as pool:
        owner = pool.submit(discover, source(), a, sessions, settings)
        try:
            assert started.wait(10)
            competing = adapter([])
            with pytest.raises(BusySource):
                discover(source(), competing, sessions, settings)
            competing.fetch.assert_not_called()
            assert (
                discover(
                    source("other"), adapter([job(board="other")]), sessions, settings
                ).inserted
                == 1
            )
        finally:
            release.set()
        assert owner.result().inserted == 1


def test_simultaneous_conflict_accounting(sessions):
    barrier = Barrier(2)

    def attempt(title):
        with sessions.begin() as s:
            s.connection()
            barrier.wait(timeout=10)
            return JobRepository(s).upsert([job(i, title=title) for i in range(30)])

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["one", "two"])) == [(0, 30), (30, 0)]
    with sessions() as s:
        assert len(set(s.scalars(select(Job.title)))) == 1


def test_mixed_scope_reviews_preserve_exact_exclusions(sessions):
    with sessions.begin() as s:
        rows = [
            job("g"),
            job("l", source="lever"),
            job("live", is_fixture=False),
            job("a", source="ashby", is_fixture=False),
        ]
        rows = [j.model_copy(update={"company": "MiXeD"}) for j in rows]
        JobRepository(s).upsert(rows)
        ids = dict(s.execute(select(Job.external_id, Job.id)).all())
        assert duplicate_reviews(s, [*rows, rows[0]]) == [
            manual("g", ids["l"]),
            manual("l", ids["g"]),
            manual("live", ids["a"]),
            manual("a", ids["live"]),
            manual("g", ids["l"]),
        ]


def test_duplicate_and_importer_use_only_the_bound_workspace(tmp_path, monkeypatch, settings):
    import os
    from contextlib import ExitStack
    from pathlib import Path
    from unittest.mock import patch

    from app.applications.assisted import prepare
    from app.dashboard.ownership import namespace, verify_database
    from app.models import Application, ApplicationHistory
    from app.repositories.planning import state

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from benchmark_ingestion import database as temporary_database

    with patch.dict(os.environ), ExitStack() as stack:
        factories = []
        for index in range(2):
            db, owner, _ = stack.enter_context(
                temporary_database(tmp_path.resolve(), 45458 + index, str(index))
            )
            scoped = sessionmaker(db)
            factories.append(scoped)
            with scoped.begin() as s:
                verify_database(s, namespace(owner))
        left, right = factories
        with left.begin() as s:
            JobRepository(s).upsert([job(source="lever")])
            plan = state(s)
            reference = identify(job().model_dump(mode="json")).legacy_key
            plan.data = {
                **plan.data,
                "saved": [reference],
                "evaluations": {reference: "review"},
                "manual_review": [reference],
                "approved_hash": "a" * 64,
            }
            original = plan.data.copy()
            prepare(
                s,
                dict(
                    kind="real_opportunity_local_preparation",
                    url=str(job().application_url),
                    track="summer_2027",
                    job_key=reference,
                    company="Lab 0",
                    title="A-B",
                    answers=[],
                    blockers=[],
                    package_hash="a" * 64,
                ),
                "r3-record",
            )

        def history():
            with left() as s:
                return [
                    s.execute(select(m.__table__)).one() for m in (Application, ApplicationHistory)
                ]

        old = history()
        rendezvous = Barrier(2)

        def attempt(factory):
            def both_claimed(_):
                rendezvous.wait(timeout=15)
                return FetchResult([job()], 1, 0)

            a = Mock()
            a.fetch.side_effect = both_claimed
            return discover(source(), a, factory, settings)

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(attempt, factories)
        with left.begin() as one, right.begin() as two:
            assert a.inserted == b.inserted == 1
            assert one.get(DiscoveryRun, a.run_id).counts["duplicate_reviews"] == [manual("0", 1)]
            assert "duplicate_reviews" not in two.get(DiscoveryRun, b.run_id).counts
            assert two.get(DiscoveryRun, a.run_id) is None
            assert two.scalar(select(Application)) is None
            assert state(one).data == original and not state(two).data["saved"]
        assert history() == old


def test_statement_growth_is_bounded_by_chunks(sessions, settings):
    from sqlalchemy import event

    rows = [job(i) for i in range(513)]
    engine = sessions.kw["bind"]
    calls = []

    def count(conn, cursor, sql, params, context, many):
        calls.append((len(params), many))

    event.listen(engine, "before_cursor_execute", count)
    try:
        discover(source(), adapter(rows), sessions, settings)
        first = len(calls)
        calls.clear()
        result = discover(source(), adapter(rows), sessions, settings)
        assert result.updated == 513 and result.inserted == 0
        assert (first, len(calls)) == (8, 11)
        assert max(n for n, _ in calls) <= 4096
    finally:
        event.remove(engine, "before_cursor_execute", count)


def test_bulk_refresh_does_not_need_lazy_reads(sessions):
    from sqlalchemy import event

    rows = [job(i) for i in range(270)]
    with sessions.begin() as s:
        repo = JobRepository(s)
        repo.upsert(rows)
        loaded = list(s.scalars(select(Job).order_by(Job.id)))
        changed = [r.model_copy(update={"description": None, "discovered_at": NEXT}) for r in rows]
        assert repo.upsert(changed) == (0, len(rows))

        def unexpected(*args):
            pytest.fail("retained jobs must already reflect committed column values")

        engine = sessions.kw["bind"]
        event.listen(engine, "before_cursor_execute", unexpected)
        try:
            assert all(
                row.description is None and row.last_seen_at == NEXT and row.discovered_at == NOW
                for row in loaded
            )
        finally:
            event.remove(engine, "before_cursor_execute", unexpected)


def test_review_matches_are_per_original_title_across_batches(sessions, settings):
    data = [job(i, source="ashby") for i in range(258)]
    with sessions.begin() as s:
        JobRepository(s).upsert(data)
    rows = [job(i) for i in range(258)]
    rows.append(job(0, title="Different"))
    result = discover(source(), adapter(rows), sessions, settings)
    with sessions() as s:
        saved = s.get(DiscoveryRun, result.run_id)
        assert saved.counts["duplicate_reviews"] == [manual(str(i), i + 1) for i in range(258)]
        assert (
            s.scalar(select(Job.title).where(Job.source == "greenhouse", Job.external_id == "0"))
            == "Different"
        )
