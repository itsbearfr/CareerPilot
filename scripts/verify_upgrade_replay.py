"""Rehearse profile upgrade and flag rollback in a disposable installation."""

import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from benchmark_ingestion import initialize
from board_smoke import provision
from student_identity import URL_KEYS, offline
from workbench_demo import cluster


def main():
    private = initialize()
    root = Path.cwd().resolve()
    net = []
    offline(net)
    sys.path.append(str(root / "backend/tests"))
    from alembic import command
    from alembic.config import Config
    from app.dashboard.student import target
    from app.repositories.planning import initialize as create_schema
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from test_candidate_profiles import (
        GRANT,
        KEY,
        LEGACY,
        Backfill,
        Conflict,
        Profiles,
        client,
        legacy,
        m,
        seed_legacy,
    )

    with tempfile.TemporaryDirectory(prefix="ingestion-legacy-profile-", dir=private) as name:
        folder = Path(name).resolve()
        assert folder.parent == private and not folder.is_symlink()
        with cluster(folder, 45645) as url:
            os.environ.update(dict.fromkeys(URL_KEYS, url))
            engine = create_engine(url, hide_parameters=True)
            try:
                target(engine, folder)
                with engine.connect() as c:
                    assert (
                        c.scalar(text("SELECT to_regclass('dashboard_local.planning_state')"))
                        is None
                    )
                create_schema(engine)
                command.upgrade(Config(str(root / "alembic.ini")), "head")
                provision(engine)
                sessions = sessionmaker(bind=engine)
                store = Profiles(sessions)
                original = seed_legacy(store)
                assert original["unrecognized"] == {"retain": True}
                assert original["preferences"]["future"] == {"v": 3}
                assert original["saved"] == ["old"]

                def stop():
                    raise InterruptedError

                task = Backfill(store, LEGACY)
                request = m.ImportRequest(apply=True, source_sha256=task.preview()[0].source_sha256)
                for _ in range(2):
                    try:
                        task.run(request, after_checkpoint=stop)
                    except InterruptedError:
                        pass
                    else:
                        raise AssertionError("missed interruption")
                    assert (
                        store.read() is None
                        and task.preview()[0].state == "pending"
                        and legacy(store) == original
                    )
                    try:
                        Backfill(
                            Profiles(sessions, owner="different", workspace="different"), LEGACY
                        )
                    except Conflict:
                        pass
                    else:
                        raise AssertionError("foreign access")
                    engine.dispose()
                    target(engine, folder)
                sync = Barrier(2)

                def complete(n):
                    sync.wait(10)
                    return Backfill(Profiles(sessions), LEGACY).run(request)

                with ThreadPoolExecutor(2) as pool:
                    reports = list(pool.map(complete, range(2)))
                assert all(r.integrity for r in reports)
                assert reports[0] == reports[1] and len(store.history()) == 1
                with client(
                    store, profile=LEGACY, assistant_config={"storage_root": folder / "documents"}
                ) as v2:
                    viewed = v2.get("/api/v2/profile").json()
                    assert viewed["version"] == 1 and viewed["resumes"][0]["sha256"] == KEY
                    change = v2.put(
                        "/api/v2/preferences",
                        json=dict(
                            expected_version=1,
                            preferences=dict(
                                cities=["Example"], amount="25000", currency="INR", period="month"
                            ),
                        ),
                    )
                    assert change.is_success
                with client(
                    store,
                    enabled=False,
                    profile=LEGACY,
                    assistant_config={"storage_root": folder / "documents"},
                ) as old:
                    assert old.get("/api/v2/profile").status_code == 404
                    product = old.get("/api/product").json()
                    assert product["profile"] == LEGACY and product["packages"] == [GRANT]
                with client(
                    store, profile=LEGACY, assistant_config={"storage_root": folder / "documents"}
                ) as fresh:
                    current = fresh.get("/api/v2/profile").json()
                    assert current["version"] == 2 and current["resumes"] == viewed["resumes"]
                assert (
                    task.run(request).integrity
                    and legacy(store) == original
                    and store.read().version == 2
                )
                print("Interrupted twice. Wrong owner refused. Two contenders, one snapshot.")
                print("V2 edit, rollback, grant, digest and replay passed.")
            finally:
                engine.dispose()
    assert not net and not folder.exists()
    print("Disposable installation removed. Zero external attempts.")


if __name__ == "__main__":
    main()
