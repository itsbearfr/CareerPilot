"""Local R3 controls. Measure overlapping readers separately from ingestion latency."""

import argparse
import json
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from benchmark_ingestion import (
    Batch,
    database,
    digest,
    fixture,
    initialize,
    measured,
    settings,
    snapshot,
)
from workbench_demo import ROOT


def dense(engine, emit):
    from app.models import DiscoveryRun
    from app.repositories.jobs import JobRepository
    from app.services.discovery import discover
    from sqlalchemy.orm import sessionmaker

    sessions = sessionmaker(engine)
    config = settings(engine)
    source, rows = fixture(500)
    targets = [r.model_copy(update=dict(company="Lab")) for r in rows]
    alternatives = [
        r.model_copy(
            update=dict(source="lever", company="LAB", title=r.title if i % 20 == 0 else "Other")
        )
        for i, r in enumerate(rows)
    ]
    with sessions.begin() as s:
        JobRepository(s).upsert(alternatives)
    adapter = Batch(targets, {"coverage": "partial"})
    for trial in range(4):
        result, metrics = measured(engine, lambda: discover(source, adapter, sessions, config))
        with sessions() as s:
            reviews = s.get(DiscoveryRun, result.run_id).counts["duplicate_reviews"]
            assert len(reviews) == 5500
            assert sum(r["status"] == "coverage_incomplete" for r in reviews) == 500
        if trial:
            emit("dense", 500, trial, **metrics, **snapshot(sessions, result))


def readers(engine, owner, folder, size, emit):
    from alembic import command
    from alembic.config import Config
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import WorkspaceHost
    from app.profiles.database import upgrade
    from app.services.discovery import discover
    from app.workbench.accounts import Accounts
    from app.workbench.ranking import Spec, rank
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    for ini in ("browser_alembic.ini", "outreach_alembic.ini", "pilot_alembic.ini"):
        command.upgrade(Config(str(ROOT / ini)), "head")
    upgrade(engine)
    source, rows = fixture(size)
    base = json.loads((ROOT / "backend/tests/fixtures/v2_baseline.json").read_text("utf8"))[
        "catalog"
    ][0]
    catalog = [
        dict(
            base,
            company=r.company,
            external_id=r.external_id,
            board=r.board,
            application_url=str(r.application_url),
            is_fixture=False,
            required_skills=["Python", "SQL"],
        )
        for r in rows
    ]
    token = secrets.token_urlsafe(36)
    accounts = Accounts({token: owner}.get, {owner}, enabled=True)
    app = create_dashboard(
        engine,
        secrets.token_urlsafe(36),
        port=8021,
        accounts=accounts,
        principal=owner,
        storage_root=folder / "documents",
        profiles_enabled=True,
        aurora_enabled=True,
        aurora_connected=True,
        catalog=catalog,
    )
    host = WorkspaceHost(accounts, [app])
    origin = "http://127.0.0.1:8021"
    sessions = sessionmaker(engine)
    config = settings(engine)
    discover(source, Batch(rows[:256]), sessions, config)
    path = "/api/v2/aurora"
    with TestClient(
        host, base_url=origin, headers={"Origin": origin}, cookies={"cp_local": token}
    ) as client:

        def get(path):
            r = client.get(path)
            assert r.status_code == 200, r.status_code
            return r.json()

        def overview():
            result = get(path)
            assert result["total"] == size
            return result

        view = overview()
        params = dict(version=view["version"], profileVersion=view["profileVersion"], text="Python")

        def search():
            response = client.post(path + "/search", json=params)
            assert response.status_code == 200, response.status_code
            return response.json()

        def ranking(spec):
            return rank(catalog, spec, [], rows[0].discovered_at)

        keyword = Spec(roles=["backend"], preferred=["Python"])
        bm = Spec(roles=["backend"], preferred=["Python"], retrieval="bm25")
        for name, operation in (
            ("session", lambda: get("/api/v2/session")),
            ("overview", overview),
            ("search", search),
            ("keyword", lambda: ranking(keyword)),
            ("bm25", lambda: ranking(bm)),
        ):
            operation()
            for trial in range(1, 4):
                result, stats = measured(engine, operation)
                emit(
                    name,
                    size,
                    trial,
                    **stats,
                    signature=digest(result) if name in {"keyword", "bm25"} else None,
                )

        # Coordinate the final commit, so all four reads overlap an uncommitted update.
        for trial in range(4):
            overlap = overlap_read(sessions, source, rows[:256], config, overview)
            if trial:
                emit("four", size, trial, seconds=overlap)


def overlap_read(sessions, source, rows, config, overview):
    from app.models import Job
    from app.services.discovery import discover
    from sqlalchemy import event, select

    ready, done = Event(), Event()

    def wait(session):
        ready.set()
        if not done.wait(90):
            raise TimeoutError("readers_blocked")

    def title():
        with sessions() as s:
            return s.scalar(select(Job.title).order_by(Job.id).limit(1))

    initial = title()
    changed = [r.model_copy(update={"title": initial + "!"}) for r in rows]
    event.listen(sessions, "before_commit", wait)
    try:
        with ThreadPoolExecutor(1) as writer:
            pending = writer.submit(discover, source, Batch(changed), sessions, config)
            try:
                if not ready.wait(60):
                    raise TimeoutError("writer_not_ready")
                assert title() == initial
                start = time.perf_counter()
                with ThreadPoolExecutor(4) as readers:
                    results = [readers.submit(overview) for _ in range(4)]
                    for result in results:
                        result.result()
                duration = time.perf_counter() - start
            finally:
                done.set()
            assert pending.result().updated == len(rows)
            assert title() == initial + "!"
    finally:
        event.remove(sessions, "before_commit", wait)
    return round(duration, 5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument(
        "--sizes", nargs="+", type=int, choices=[500, 5000, 10000], default=[500, 5000, 10000]
    )
    args = parser.parse_args()
    if not args.label.isalnum():
        parser.error("invalid label")
    private = initialize()
    with (private / f"readers-{args.label}.jsonl").open("x", encoding="utf8") as out:

        def emit(name, size, trial, **metrics):
            out.write(json.dumps(dict(case=name, size=size, trial=trial, **metrics)) + "\n")
            out.flush()
            if trial == 3:
                print(size, name, metrics["seconds"], flush=True)

        with database(private, 45456) as (engine, _, _):
            dense(engine, emit)
        for size in args.sizes:
            with database(private, 45456) as (engine, owner, folder):
                readers(engine, owner, folder, size, emit)


if __name__ == "__main__":
    main()
