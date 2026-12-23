"""Paired, synthetic discovery benchmark. Only script-created loopback clusters are accepted."""

import argparse
import gc
import hashlib
import json
import os
import secrets
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from workbench_demo import ROOT, clean_environment, cluster

_RUN = os.environ.get("CAREERPILOT_EVAL_RUN", "")


def evidence_root(private, default):
    import re

    if not _RUN:
        return private / default
    path = private / _RUN
    if not re.fullmatch("eval-[a-f0-9]{10}", _RUN) or path.resolve() != path or not path.is_dir():
        raise ValueError("private_evaluation_directory_required")
    return path


def initialize():
    os.chdir(ROOT)
    os.environ.pop("TEST_DATABASE_URL", None)
    env = clean_environment()
    os.environ.clear()
    os.environ.update(env)
    sys.path.insert(0, str(ROOT / "backend"))
    private = ROOT / "private"
    if private.resolve().parent != ROOT or private.is_symlink():
        raise ValueError("private_path_required")
    private.mkdir(exist_ok=True)
    return private


@contextmanager
def database(private, port=45455, workspace="one", *, account="benchmark"):
    from alembic import command
    from alembic.config import Config
    from app.dashboard.ownership import namespace, provision_empty, verify_database
    from app.workbench.accounts import Principal
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    owner = Principal(account, workspace)
    with tempfile.TemporaryDirectory(dir=private, prefix="ingestion-") as tmp:
        folder = Path(tmp).resolve()
        if folder.parent != private:
            raise ValueError("unsafe_test_path")
        with cluster(folder, port) as url:
            for k in (
                "TEST_DATABASE_URL",
                "DATABASE_URL",
                "BROWSER_TEST_DATABASE_URL",
                "OUTREACH_DATABASE_URL",
                "PILOT_DATABASE_URL",
            ):
                os.environ[k] = url
            engine = create_engine(url, hide_parameters=True)

            def verify():
                with engine.connect() as c:
                    if (
                        engine.url.host != "127.0.0.1"
                        or engine.url.port != port
                        or Path(c.scalar(text("SHOW data_directory"))).resolve() != folder / "data"
                        or c.execute(
                            text(
                                "SELECT current_database(),current_user,pg_get_userbyid(datdba),"
                                "shobj_description(oid,'pg_database') FROM pg_database "
                                "WHERE datname=current_database()"
                            )
                        ).one()
                        != (
                            "careerpilot_test",
                            "phase0_test",
                            "phase0_test",
                            "careerpilot-phase0-disposable",
                        )
                    ):
                        raise ValueError("unexpected_target")

            try:
                verify()
                provision_empty(engine, owner)
                command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
                with Session(engine) as session:
                    verify_database(session, namespace(owner))
                yield engine, owner, folder
            finally:
                try:
                    verify()
                finally:
                    engine.dispose()


def fixture(size):
    from app.core.config import SourceConfig
    from app.schemas import NormalizedJob

    data = json.loads((ROOT / "backend/tests/fixtures/v2_baseline.json").read_text("utf8"))
    now = datetime.fromisoformat(data["now"])
    board = "baseline" if size == 500 else f"scale{size}"
    source = SourceConfig(id="phase0", adapter="greenhouse", board=board, company="Synthetic")
    rows = []
    for i in range(size):
        item = dict(
            data["catalog"][0],
            company=f"Synthetic Lab {i:04d}",
            external_id=str(i),
            application_url=f"https://baseline.invalid/jobs/{i}",
            board=board,
        )
        rows.append(NormalizedJob.model_validate(dict(item, discovered_at=now)))
    return source, rows


def mixed(rows):
    size = len(rows)
    moment = rows[0].discovered_at + timedelta(hours=4)
    result = []
    for i, row in enumerate(rows):
        changes = {"discovered_at": moment}
        if i < size // 2:
            changes.update(title=f"Changed {i}", location=None)
        elif i < 3 * size // 4:
            changes.update(external_id=f"new-{i}", company=f"New Lab {i}")
        else:
            changes.update(external_id=str(i - 3 * size // 4), title="Last observation")
        result.append(row.model_copy(update=changes))
    return result


class Batch:
    def __init__(self, rows, evidence=None):
        from app.adapters.base import FetchResult

        self.result = FetchResult(rows, len(rows), 0, evidence or {})

    def fetch(self, source):
        return self.result


def settings(engine):
    from app.core.config import Settings

    return Settings(
        _env_file=None,
        database_url=engine.url.render_as_string(hide_password=False),
        discovery_api_key=secrets.token_hex(32),
    )


class Counters:
    """Capture statement shape only. No SQL text or bind values are stored."""

    def __init__(self):
        self.counts = Counter()
        self.many = Counter()
        self.rows = Counter()
        self.largest = Counter()
        self.max_binds = Counter()
        self.total_bytes = Counter()

    def tick(self, conn, cursor, sql, params, context, many):
        tag = context.execution_options.get("ingestion_path")
        if tag is None:
            tag = (
                "claim"
                if "pg_try_advisory" in sql
                else "run"
                if "discovery_runs" in sql
                else "insert"
                if sql.startswith("INSERT")
                else "update"
                if sql.startswith("UPDATE")
                else "review"
            )
        self.counts[tag] += 1
        self.many[tag] += int(many)
        self.rows[tag] += context.execution_options.get("ingestion_rows", 1)
        length = len(sql.encode())
        self.total_bytes[tag] += length
        self.largest[tag] = max(self.largest[tag], length)
        self.max_binds[tag] = max(self.max_binds[tag], len(params))


def rss_reader():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Usage(ctypes.Structure):
            _fields_ = [
                ("size", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("working", ctypes.c_size_t),
                ("rest", ctypes.c_size_t * 6),
            ]

        get = ctypes.windll.psapi.GetProcessMemoryInfo
        get.argtypes = (wintypes.HANDLE, ctypes.POINTER(Usage), wintypes.DWORD)
        info = Usage()
        info.size = ctypes.sizeof(info)

        def windows():
            if not get(-1, ctypes.byref(info), info.size):
                raise OSError("memory_sample_failed")
            return info.working

        return windows
    if Path("/proc/self/statm").exists():
        return lambda: (
            int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        )
    raise RuntimeError("RSS sampling requires Windows or Linux")


def measured(engine, fn):
    from sqlalchemy import event

    stats = Counters()
    gc.collect()
    rss = rss_reader()
    stop = threading.Event()
    first = peak = rss()

    def sample():
        nonlocal peak
        while not stop.wait(0.02):
            peak = max(peak, rss())

    thread = threading.Thread(target=sample)
    event.listen(engine, "before_cursor_execute", stats.tick)
    thread.start()
    try:
        start = time.perf_counter()
        result = fn()
        elapsed = time.perf_counter() - start
    finally:
        stop.set()
        thread.join()
        event.remove(engine, "before_cursor_execute", stats.tick)
    peak = max(peak, rss())
    return result, dict(
        seconds=round(elapsed, 5),
        peak=peak,
        start_rss=first,
        calls=sum(stats.counts.values()),
        **vars(stats),
    )


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def snapshot(sessions, result):
    from app.models import DiscoveryRun, Job
    from sqlalchemy import select

    with sessions() as session:
        rows = session.execute(select(Job.__table__).order_by(Job.id)).mappings()
        records = [dict(r) for r in rows]
        run = session.get(DiscoveryRun, result.run_id)
        assert run.finished_at >= run.started_at
        return dict(
            records=len(records),
            jobs=digest(records),
            response=result.model_dump(exclude={"run_id"}),
            run=digest([run.source_id, run.mode, run.status, run.error_code, run.counts]),
        )


def trial(engine, size, emit):
    from app.services.discovery import discover
    from sqlalchemy.orm import sessionmaker

    source, rows = fixture(size)
    sessions = sessionmaker(engine)
    config = settings(engine)
    for name, values in (("initial", rows), ("repeat", rows), ("mixed", mixed(rows))):
        adapter = Batch(
            values, {"coverage": "partial", "synthetic": True} if name == "mixed" else {}
        )
        before = digest([r.model_dump() for r in values])
        result, metrics = measured(
            engine, lambda adapter=adapter: discover(source, adapter, sessions, config)
        )
        assert before == digest([r.model_dump() for r in values])
        state = snapshot(sessions, result)
        new = size if name == "initial" else size // 4 if name == "mixed" else 0
        changed = 0 if name == "initial" else size // 2 if name == "mixed" else size
        assert (result.inserted, result.updated) == (new, changed)
        assert state["records"] == size + (size // 4 if name == "mixed" else 0)
        emit(name, dict(input=before, **state, **metrics))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--sizes", nargs="+", type=int, choices=[500, 5000, 10000], default=[500, 5000, 10000]
    )
    args = parser.parse_args()
    if not args.label.isalnum() or not 1 <= args.runs <= 10:
        parser.error("invalid label or runs")
    private = initialize()
    with (private / f"ingestion-{args.label}.jsonl").open("x", encoding="utf8") as out:
        for rep in range(args.runs):
            for size in args.sizes:

                def emit(name, result, size=size, rep=rep):
                    out.write(
                        json.dumps(dict(size=size, trial=rep + 1, case=name, **result)) + "\n"
                    )
                    out.flush()
                    print(rep + 1, size, name, result["seconds"], result["calls"], flush=True)

                with database(private) as (engine, _, _):
                    trial(engine, size, emit)


if __name__ == "__main__":
    main()
