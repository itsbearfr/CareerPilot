"""Disposable, non-eager Celery delivery. SQLite transport only, no Redis or schedule."""

import json
import os
import subprocess
import sys
import threading
from contextlib import ExitStack
from pathlib import Path

from benchmark_ingestion import ROOT, initialize
from student_identity import flags, offline, space
from verify_member_worker import DUE, fixture, job, manual, outcomes, plan, start

QUEUE = "discovery"


def transport(folder, handler):
    from app.workbench.worker import broker
    from sqlalchemy.pool import NullPool

    assert folder.resolve() == folder and folder.parent == ROOT / "private"
    assert folder.name.startswith("ingestion-s12-")
    path = folder / "celery-test.sqlite"
    assert path.resolve() == path
    url = "sqla+sqlite:///" + path.as_posix()
    app, _ = broker(None, url, eager=False, domain=handler)
    app.conf.update(
        worker_enable_remote_control=False,
        worker_hijack_root_logger=False,
        broker_connection_retry_on_startup=False,
        broker_transport_options={"poolclass": NullPool},
    )
    assert not app.conf.task_always_eager and not app.conf.task_publish_retry
    assert app.conf.broker_url == url
    return app


def consume(private):
    from app.dashboard.ownership import namespace
    from app.workbench import member_jobs
    from app.workbench.accounts import Principal
    from app.workbench.local_worker import verify
    from celery.contrib.testing.worker import start_worker
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    settings = json.loads(sys.stdin.buffer.readline(8192))
    folder = Path(settings["directory"])
    assert folder.resolve() == folder and folder.parent == private
    assert folder.name.startswith("ingestion-s12-")
    url = make_url(settings["database"])
    verify(url)
    assert url.host == "127.0.0.1" and url.port == 45532
    principal = Principal("demo-academy", "Study 3")
    engine = create_engine(url, hide_parameters=True)
    try:
        host = member_jobs.product(engine, principal, folder, fixture(), DUE)
        finished = threading.Event()
        results = []

        def handle(key, revision):
            envelope = dict(id=key, scope=namespace(principal), revision=revision, queue=QUEUE)
            state = member_jobs.deliver(host, envelope)
            results.append((revision, state))
            if len(results) == 3:
                finished.set()
            return state

        application = transport(folder, handle)
        with start_worker(
            application,
            perform_ping_check=False,
            queues=[QUEUE],
            pool="solo",
            loglevel="CRITICAL",
            shutdown_timeout=15,
        ):
            assert finished.wait(45), "worker did not complete all deliveries"
        assert sorted(results) == [(1, "done"), (1, "done"), (2, "denied")]
        application.close()
        print(json.dumps(dict(pid=os.getpid(), results=results)), flush=True)
    finally:
        engine.dispose()


def prove(private):
    from app.workbench.worker import publish

    rows = fixture()
    with ExitStack() as stack:
        target = stack.enter_context(space(private, 2))
        engine, _, folder = target
        (member,) = start(stack, [target], rows)
        member["lab"].now = DUE
        c = member["c"]
        _, ids = manual(c, plan(c))
        key = ids["job"]
        assert job(c, key)["attempts"] == 0

        def no_inline(*_):
            raise AssertionError("publisher cannot run a job")

        publisher = transport(folder, no_inline)
        try:
            task = publisher.tasks["local.work"]
            for rev in (2, 1, 1):
                assert publish(task, key, dict(queue=QUEUE, revision=rev)) == "queued"
            assert job(c, key)["attempts"] == 0
        finally:
            publisher.close()
        # A private pipe carries the disposable database binding, never the task payload.
        config = dict(
            directory=str(folder), database=engine.url.render_as_string(hide_password=False)
        )
        result = subprocess.run(
            [sys.executable, "-E", "-s", "-B", str(Path(__file__).resolve()), "--consumer"],
            input=json.dumps(config).encode() + b"\n",
            capture_output=True,
            timeout=100,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise RuntimeError("isolated Celery consumer failed")
        receipt = json.loads(result.stdout.splitlines()[-1])
        assert receipt["pid"] != os.getpid()
        assert sorted(receipt["results"]) == [[1, "done"], [1, "done"], [2, "denied"]]
        assert job(c, key)["attempts"] == 1
        outcomes(member, rows, ids["run"])
    assert not folder.exists()
    print("Non-eager Celery via SQLite, distinct process, stale revision denied, one durable run.")


if __name__ == "__main__":
    home = initialize()
    flags()
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "process"
    cache = home / "remaining/opt/Lib/site-packages"
    if cache.is_dir() and cache.resolve() == cache:
        sys.path.append(str(cache))
    attempts = []
    offline(attempts)
    if sys.argv[1:] == ["--consumer"]:
        consume(home)
    elif len(sys.argv) == 1:
        prove(home)
    else:
        raise SystemExit(2)
    assert not attempts
