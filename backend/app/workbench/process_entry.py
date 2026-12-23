"""Private one-shot host configuration on stdin followed by opaque deliveries."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine

from app.workbench import member_jobs
from app.workbench.accounts import Principal


def report(**data):
    print(json.dumps(dict(pid=os.getpid(), **data)), flush=True)


def main():
    if not member_jobs.enabled():
        raise SystemExit(2)
    attempts = []

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            addr = args[0] if event == "socket.getaddrinfo" else args[1]
            if isinstance(addr, tuple):
                addr = addr[0]
            if addr not in (None, "::1", "127.0.0.1", "localhost"):
                attempts.append(1)
                raise PermissionError("offline")

    sys.addaudithook(offline)
    # This private launch pipe is provided by the trusted local supervisor only.
    # Configuration never comes from a queue, HTTP endpoint or browser.
    config = json.loads(sys.stdin.buffer.readline(32768))
    from sqlalchemy.engine import make_url

    from app.workbench.local_worker import verify

    url = make_url(config.pop("database"))
    verify(url)
    if url.host != "127.0.0.1":
        raise SystemExit(2)
    engine = create_engine(url, hide_parameters=True)
    try:
        app = member_jobs.product(
            engine,
            Principal(*config["space"]),
            Path(config["root"]),
            config["catalogue"],
            datetime.fromisoformat(config["at"]),
        )
        if config.get("observe"):
            observe(app, config["observe"])
        report(state="ready")
        for _ in range(1024):
            raw = sys.stdin.buffer.readline(1025)
            if not raw:
                break
            if len(raw) > 1024 or not raw.endswith(b"\n"):
                raise ValueError
            try:
                state = member_jobs.deliver(app, json.loads(raw))
            except ValueError:
                state = "invalid"
            report(state=state, external=len(attempts))
            if attempts:
                raise SystemExit(3)
    finally:
        engine.dispose()


def observe(app, mode):
    """Deterministic disposable-process barrier. Never modifies or approves a job."""
    from sqlalchemy import event

    from app.repositories.planning import PlanningState

    sessions = app.state.sessions

    def pause():
        report(state="barrier")
        if sys.stdin.buffer.readline(10) != b"release\n":
            raise PermissionError

    @event.listens_for(sessions, "before_commit", insert=True)
    def watch(s):
        for row in s.dirty:
            if not isinstance(row, PlanningState) or not row.id.startswith("a10-"):
                continue
            if mode == "third" and len(row.data.get("items", {})) == 3:
                pause()
            if mode == "two" and len(row.data.get("items", {})) == 2:
                s.info["pause"] = True
            if mode == "done" and row.data.get("status") == "done":
                s.info["pause"] = True

    @event.listens_for(sessions, "after_commit")
    def committed(s):
        if s.info.pop("pause", False):
            pause()
