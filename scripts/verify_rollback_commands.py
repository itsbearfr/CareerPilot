"""Replay an original sandbox command across a member edit, restore and flag rollback."""

import os
import shutil
import sys
import tempfile
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API
from rehearse_student import capture, restore_records
from student_identity import flags, grant, host_for, login, offline, onboarding, space
from verify_occurrences import bind
from workbench_demo import cluster


def accounting(engine):
    tables = (
        "applications",
        "application_history",
        "application_attempts",
        "queue_outbox",
        "queue_inbox",
        "budget_bindings",
        "budget_reservations",
        "inference_records",
    )
    with engine.connect() as c:
        rows = {
            n: sorted(c.exec_driver_sql("SELECT to_jsonb(t)::text FROM " + n + " AS t").scalars())
            for n in tables
        }
        assert len(rows["application_attempts"]) == 1
        assert len(rows["application_history"]) == len(rows["queue_outbox"]) >= 6
        assert len(rows["budget_reservations"]) == 3
        assert (
            c.exec_driver_sql(
                "SELECT status FROM budget_reservations WHERE kind='submission'"
            ).scalar()
            == "uncertain"
        )
        assert not rows["inference_records"]
        assert (
            c.exec_driver_sql(
                "SELECT count(*) FROM queue_outbox WHERE delivered OR attempts > 0"
            ).scalar()
            == 0
        )
        assert c.exec_driver_sql("SELECT status FROM applications").scalar() == "needs_verification"
        return rows


def main():
    private = initialize()
    flags()
    net = []
    offline(net)
    sys.path.append(str(Path.cwd() / "backend/tests"))
    from app.dashboard.student import FixtureIssuer
    from app.workbench import job_queue, worker
    from app.workbench.common import clock
    from app.workbench.occurrences import member
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from test_application_postgres import ApplicationError, Command, Run, execute

    with space(private, 68, interrupt=True) as source:
        grant(source, "Author")
        host, (app,) = host_for([source], [], FixtureIssuer())
        run = Run(sessionmaker(source[0]))
        run.approve()
        run.claim()
        cmd = Command(
            event_id="original-held",
            expected_version=run.state["version"],
            action="result",
            actor="bear",
            attempt_id=run.state["attempt_id"],
            outcome="submitted",
        )
        key = run.state["application_id"]
        with run.db.begin() as s:
            original = execute(s, key, cmd, run.now)
        assert original["status"] == "needs_verification"
        before = accounting(source[0])
        with ExitStack() as stack:
            c = login(stack, host, "Author", source[1])
            assert c.get("/api/product").status_code == 403
            path = onboarding(c, "Edit")
            current = c.get("/api/v2/profile").json()
            lab, access = bind(source, app, c.cookies.get("cp_local"))
            with (
                member(app, access),
                app.state.sessions.begin() as s,
                job_queue.locked(s, app) as book,
            ):
                held, created = job_queue.reserve(
                    s, book, "documents", "rollback", 1, dict(local=True)
                )
                task = book["tasks"][held]
                attempt = worker.claim(task, clock())
                assert created and attempt == 1 and worker.finish(task, attempt, "unknown", clock())
            assert c.get(API + "/health").json()["held"] >= 1 and not lab.transport.calls
        assert accounting(source[0]) == before
        snapshot = capture(source)
        with tempfile.TemporaryDirectory(dir=private, prefix="ingestion-rollback-") as name:
            folder = Path(name).resolve()
            assert folder.parent == private
            with cluster(folder, 45599) as url, ExitStack() as cleanup:
                engine = create_engine(url, hide_parameters=True)
                cleanup.callback(engine.dispose)
                target = engine, source[1], folder
                restore_records(source, target, url)
                shutil.copytree(source[2] / "documents", folder / "documents")
                assert capture(target) == snapshot
                for mode in ("off", "local"):
                    engine.dispose()
                    with patch.dict(os.environ, CAREERPILOT_LOCAL_JOBS=mode), ExitStack() as stack:
                        host, (app,) = host_for([target], [], FixtureIssuer())
                        c = login(stack, host, "Author", target[1])
                        assert c.get("/api/product").status_code == 403
                        assert c.get("/api/v2/profile").json() == current and c.get(path).is_success
                        jobs = c.get(API + "/jobs")
                        if mode == "off":
                            assert c.get(API + "/jobs/" + held).status_code == 404
                            assert c.post(API + "/jobs/" + held + "/resume").status_code == 404
                            assert jobs.json() == dict(mode="disabled", broker="disabled", jobs=[])
                        else:
                            assert jobs.is_success and c.get(API + "/health").json()["held"] >= 1
                        lab, access = bind(target, app, c.cookies.get("cp_local"))
                        with (
                            member(app, access),
                            app.state.sessions.begin() as s,
                            job_queue.locked(s, app) as book,
                        ):
                            task = book["tasks"][held]
                            assert worker.claim(task, clock() + timedelta(days=1)) is None
                            assert task["status"] == "held" and task["attempts"] == 1
                        assert not lab.transport.calls
                    sessions = sessionmaker(engine)
                    for _ in range(2):
                        with sessions.begin() as s:
                            assert execute(s, key, cmd, run.now) == original
                    try:
                        with sessions.begin() as s:
                            execute(
                                s,
                                key,
                                Command.model_validate({**cmd.model_dump(), "actor": "manual"}),
                                run.now,
                            )
                    except ApplicationError as exc:
                        assert str(exc) == "idempotency_key_reused"
                    else:
                        raise AssertionError("changed command accepted")
                    assert accounting(engine) == before
                assert capture(source) == snapshot
    assert not net
    print(
        "Member edit, restore, jobs off and on. Four replays, two conflicts, "
        "one held attempt per ledger. Accounting unchanged. Zero external attempts."
    )


if __name__ == "__main__":
    main()
