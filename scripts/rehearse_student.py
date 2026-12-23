"""Short-lived, synthetic, loopback-only student demonstration and restore check."""

import argparse
import hashlib
import os
import shutil
import socket
import tempfile
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from evaluate_automations import fixture, protect, seed_history
from outreach_smoke import context, post
from student_identity import flags, grant, host_for, offline, space
from student_journey import DAY, display, entry, notify, practice, rehearse, student
from studio_handoff import approve_draft
from verify_occurrences import bind
from workbench_demo import cluster

CANARY = "SYNTHETIC-PRIVATE-CHECK-34"


def capture(target):
    """Compare logical table contents independent of sequence allocation and row order."""
    from app.dashboard.student import target as validate
    from sqlalchemy import inspect

    engine, _, base = target
    validate(engine, base)
    sql = engine.dialect.identifier_preparer.quote
    data = {}
    with engine.connect() as c:
        db = inspect(c)
        for schema in db.get_schema_names():
            if schema.startswith(("pg_", "information_schema")):
                continue
            for table in db.get_table_names(schema=schema):
                name = sql(schema) + "." + sql(table)
                rows = sorted(
                    r[0]
                    for r in c.exec_driver_sql("SELECT to_jsonb(t)::text FROM " + name + " AS t")
                )
                data[name] = hashlib.sha256("\n".join(rows).encode()).digest()
    files = {}
    for file in (base / "documents").rglob("*"):
        assert not file.is_symlink() and file.resolve() == file
        if file.is_file():
            files[file.relative_to(base)] = hashlib.sha256(file.read_bytes()).digest()
    assert len(files) > 1 and "dashboard_local.planning_state" in data
    return data, files


def restore_records(source, target, url):
    from unittest.mock import patch

    from alembic import command
    from alembic.config import Config
    from app.dashboard import student
    from app.repositories.planning import initialize as create_schema
    from board_smoke import provision
    from sqlalchemy import inspect
    from student_identity import URL_KEYS
    from workbench_demo import ROOT

    first, _, a = source
    second, _, b = target
    student.target(first, a)
    student.target(second, b)
    assert first.url.port != second.url.port and a != b
    snapshots = {}
    sequences = {}
    sql = first.dialect.identifier_preparer.quote
    with first.connect().execution_options(isolation_level="REPEATABLE READ") as src:
        inspector = inspect(src)
        with src.connection.driver_connection.cursor() as cur:
            for schema in inspector.get_schema_names():
                if schema.startswith(("pg_", "information_schema")):
                    continue
                for table, _ in inspector.get_sorted_table_and_fkc_names(schema=schema):
                    if table is None:
                        continue
                    name = sql(schema) + "." + sql(table)
                    with cur.copy("COPY " + name + " TO STDOUT") as copy:
                        snapshots[name] = b"".join(bytes(block) for block in copy)
                for sequence in inspector.get_sequence_names(schema=schema):
                    name = sql(schema) + "." + sql(sequence)
                    sequences[name] = cur.execute(
                        "SELECT last_value,is_called FROM " + name
                    ).fetchone()
    # Recreate structure from the locked migrations. Never drop or overwrite a table.
    create_schema(second)
    with patch.dict(os.environ, dict.fromkeys(URL_KEYS, url)):
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        provision(second)
    student.target(second, b)
    with second.begin() as dst, dst.connection.driver_connection.cursor() as cur:
        for name, payload in snapshots.items():
            if not payload:
                continue
            if cur.execute("SELECT EXISTS (SELECT FROM " + name + ")").fetchone()[0]:
                with cur.copy("COPY " + name + " TO STDOUT") as copy:
                    assert b"".join(bytes(block) for block in copy) == payload, name
            else:
                with cur.copy("COPY " + name + " FROM STDIN") as copy:
                    copy.write(payload)
        for name, (value, called) in sequences.items():
            cur.execute("SELECT setval(%s::regclass,%s,%s)", (name, value, called))
            assert cur.execute("SELECT last_value,is_called FROM " + name).fetchone() == (
                value,
                called,
            )


def transfer(source, private, held, actor):
    from app.dashboard import student as identity
    from app.repositories.planning import PlanningState
    from app.workbench import job_queue
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    before = capture(source)

    with tempfile.TemporaryDirectory(dir=private, prefix="ingestion-restore-") as tmp:
        folder = Path(tmp).resolve()
        assert folder.parent == private
        with cluster(folder, 45534) as url:
            engine = create_engine(url, hide_parameters=True)
            target = engine, source[1], folder
            try:
                identity.target(engine, folder)
                assert source[0].url.port != engine.url.port
                with engine.connect() as c:
                    assert (
                        c.scalar(text("SELECT to_regclass('dashboard_local.planning_state')"))
                        is None
                    )
                restore_records(source, target, url)
                shutil.copytree(source[2] / "documents", folder / "documents")
                assert capture(target) == before == capture(source)
                with Session(engine) as s:
                    directory = identity.directory(s, target[1])
                    assert directory.data["people"][actor]["role"] == "owner"
                    item = s.get(PlanningState, job_queue.INDEX).data["tasks"][held]
                    assert item["status"] == "held" and item["error"] == "reconciliation"
                print(
                    "Restore matched",
                    len(before[0]),
                    "tables and",
                    len(before[1]),
                    "files. Membership and hold retained.",
                )
            finally:
                engine.dispose()


def journey(stack, target, app, host, ctx, page, width, other, screens):
    from app.opportunities.identity import legacy_key
    from app.workbench import job_queue, worker
    from app.workbench.common import clock
    from app.workbench.occurrences import member
    from fastapi.testclient import TestClient
    from playwright.sync_api import expect

    page.get_by_role("button", name="Sign in to the local demo").press("Enter")
    page.get_by_role("button", name="Study " + str(1 if width == 1440 else 2)).press("Enter")
    expect(page.get_by_role("link", name="Workspaces and sign out")).to_be_visible()
    session = next(v["value"] for v in ctx.cookies() if v["name"] == "cp_local")
    c = stack.enter_context(TestClient(host, base_url=ORIGIN, headers={"Origin": ORIGIN}))
    c.cookies.set("cp_local", session, domain="127.0.0.1", path="/")
    assert c.get("/api/v2/profile").json() is None and not c.get(API + "/assistant").json()["turns"]
    lab, access = bind(target, app, session)
    app.state.report_lab = lab
    app.state.agenda_clock = lambda: DAY
    doc = protect(c, app, access, str(width))
    m = dict(c=c, app=app, lab=lab, grant=access, doc=doc)
    student(m)
    seed_history(target, app.state.catalog)
    thread = str(uuid4())
    for question in ("Find Python internships", "Explain the first match"):
        state = c.get(API).json()
        answer = c.post(
            API + "/assistant",
            json=dict(
                thread=thread,
                operation=str(uuid4()),
                text=question,
                version=state["version"],
                profileVersion=state["profileVersion"],
            ),
        )
        answer.raise_for_status()
    turns = c.get(API + "/assistant").json()["turns"]
    assert len(turns) == 2 and any(t.get("rows") for t in turns)
    generated = approve_draft(c, "ai")["files"]["pdf"]["sha256"]
    assert generated != doc
    role = next(r for r in app.state.catalog if r["external_id"] == "silver")
    args = dict(key=legacy_key(role), document=doc)
    preview = post(c, **args)
    saved = post(c, **args, action="save", binding=preview["binding"], operation=str(uuid4()))
    assert saved["attachment"]["version"] == 2
    assert c.get(API + "/reports").json()["counts"]["submissions"] == 0
    key = notify(
        m, 1, "Interview round 1 confirmed 2027-01-11T10:30Z", thread="fixture-" + str(width)
    )
    assert entry(c, key)["local"] == "2027-01-11 16:00"
    assert key == notify(
        m, 2, "Interview round 1 rescheduled 2027-01-11T20:00Z", thread="fixture-" + str(width)
    )
    notify(m, 3, "Please share availability Friday at 3")
    assert entry(c, key)["local"] == "2027-01-12 01:30"
    practice(m, other, key, extra_pdf=generated)
    with member(app, access), app.state.sessions.begin() as s, job_queue.locked(s, app) as book:
        held, created = job_queue.reserve(
            s, book, "documents", "restore-fixture", 1, dict(note=CANARY)
        )
        assert created
        task = book["tasks"][held]
        attempt = worker.claim(task, clock())
        assert attempt and worker.finish(task, attempt, "unknown", clock())
    for path in ("/jobs/" + held, "/health", "/reports", "/jobs"):
        response = c.get(API + path)
        assert response.is_success and CANARY not in response.text
    assert c.get(API + "/health").json()["held"] >= 1
    # The fixture wrote through a separate client after the page loaded.
    page.reload()
    display(page, screens, width)
    rehearse(page, screens, width)
    assert CANARY not in page.locator("body").inner_text()
    assert not lab.transport.calls
    blob = c.get("/api/product/assistant/download/" + doc + "/original").content
    assert hashlib.sha256(blob).hexdigest() == doc
    print(
        width,
        "connected onboarding, search, conversation, CV, review, response and practice passed",
    )
    return held, host.accounts.get(session).actor


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--demo", action="store_true")
    parser.add_argument("--seconds", type=int, default=300)
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.seconds <= 600:
        parser.error("Use normal Python and 1 to 600 seconds")
    installed = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    private = initialize()
    if installed and Path(installed).is_absolute() and Path(installed).is_dir():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = installed
    net = []
    offline(net)
    flags()
    import time

    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import TimeoutError as BrowserTimeout
    from playwright.sync_api import sync_playwright
    from student_identity import login
    from studio_cases import roles

    with ExitStack() as stack:
        targets = [
            stack.enter_context(space(private, i, interrupt=args.verify and i == 0))
            for i in range(1 if args.demo else 2)
        ]
        host, apps = host_for(targets, [*roles(), *fixture()], FixtureIssuer(time.monotonic))
        for i, t in enumerate(targets):
            grant(t, "student" + str(i))
        stack.enter_context(serving(host))
        pw = stack.enter_context(sync_playwright())
        options = {}
        chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        if args.demo and chrome.is_file():
            options["executable_path"] = str(chrome)
        web = pw.chromium.launch(
            **options,
            headless=not args.demo,
            args=[
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        stack.callback(web.close)
        for i, t in enumerate(targets):
            width = (1440, 390)[i]
            ctx = context(web, "unused", width, net)
            ctx.clear_cookies()
            ctx.add_cookies(
                [
                    dict(
                        name="cp_fixture",
                        value=host.accounts.issuer.issue("student" + str(i)),
                        url=ORIGIN,
                        httpOnly=True,
                        sameSite="Strict",
                    )
                ]
            )
            page = ctx.new_page()
            page.goto(ORIGIN + "/student")
            if args.demo:
                print("Local student fixture. Close this tab to discard the session.", flush=True)
                try:
                    page.wait_for_event("close", timeout=args.seconds * 1000)
                except BrowserTimeout:
                    pass
            else:
                other = login(stack, host, "student" + str(1 - i), targets[1 - i][1])
                folder = Path(
                    stack.enter_context(tempfile.TemporaryDirectory(dir=private, prefix="views-"))
                )
                held, actor = journey(
                    stack, t, apps[i], host, ctx, page, width, dict(c=other), folder
                )
                if i == 0:
                    transfer(t, private, held, actor)
                ctx.close()
    assert not net and not any(t[2].exists() for t in targets)
    for port in [8022, 45530] + ([] if args.demo else [45531, 45534]):
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0
    print("Shutdown verified. Created directories and listeners gone. External attempts", len(net))


if __name__ == "__main__":
    main()
