"""Authenticated synthetic occurrences through a real loopback HTTP listener."""

import json
import os
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from http.client import HTTPConnection
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API, client
from outreach_smoke import isolated
from studio_smoke import host_for
from verify_builder import NOW

DUE = NOW + timedelta(minutes=1)
ROOT = API + "/automations"


def bind(target, app, token, now=NOW):
    from app.dashboard.ownership import Grant, namespace
    from app.workbench.simulation import Recording, Rehearsal

    engine, owner, folder = target
    lab = Rehearsal(engine, namespace(owner), folder, now, Recording(engine))
    app.state.automation_lab = lab
    app.state.automation_clock = lambda: lab.now
    return lab, Grant(app.state.accounts, token, owner)


@contextmanager
def listener(app, grant, port=8039):
    import uvicorn
    from app.workbench import occurrences as occ

    auth = secrets.token_urlsafe(36)
    api = occ.machine(app, grant, auth, port)
    server = uvicorn.Server(
        uvicorn.Config(
            api,
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
            lifespan="off",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    def post(body, status=200, headers=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            conn.request(
                "POST",
                occ.PATH,
                json.dumps(body),
                {
                    "Content-Type": "application/json",
                    "Origin": "http://127.0.0.1:" + str(port),
                    "X-Automation-Key": auth,
                    **(headers or {}),
                },
            )
            result = conn.getresponse()
            value = json.loads(result.read())
            assert result.status == status, (result.status, status, value.get("detail"))
            return value
        finally:
            conn.close()

    try:
        deadline = time.monotonic() + 20
        while not server.started:
            assert time.monotonic() < deadline and thread.is_alive()
            time.sleep(0.05)
        yield post
    finally:
        server.should_exit = True
        thread.join(15)
        assert not thread.is_alive()


def created(c, plan=None, **params):
    templates = c.get(ROOT).json()["templates"]
    body = dict(rule=plan or templates["Morning digest"]["rule"], **params)
    res = c.post(ROOT, json=dict(action="preview", **body))
    res.raise_for_status()
    result = c.post(ROOT, json=dict(action="save", stamp=res.json()["stamp"], **body))
    result.raise_for_status()
    return result.json()


def done(c, key, expected="done"):
    end = time.monotonic() + 20
    while True:
        job = c.get(API + "/jobs/" + key).json()
        if job["status"] == expected:
            return job
        assert job["status"] in {"working", "queued"} and time.monotonic() < end, job
        time.sleep(0.04)


def event(saved, at=DUE):
    return dict(uid=saved["uid"], revision=len(saved["versions"]), at=at.isoformat())


def manual_payload(saved):
    from automation_rehearsal import compile_manual

    for at, now in (
        (DUE, NOW),
        (DUE, DUE + timedelta(minutes=16)),
        (DUE + timedelta(minutes=1), DUE + timedelta(minutes=1)),
        (DUE + timedelta(days=1), DUE + timedelta(days=1)),
        (DUE.replace(tzinfo=None), DUE),
    ):
        try:
            compile_manual(saved, at, now)
        except ValueError:
            continue
        raise AssertionError("invalid occurrence accepted")
    for bad in ({**saved, "uid": "={{ $env.TEST }}"}, {**saved, "status": "paused"}):
        try:
            compile_manual(bad, DUE, DUE)
        except ValueError:
            continue
        raise AssertionError("unsafe snapshot accepted")
    flow = compile_manual(saved, DUE, DUE)
    start, request = flow["nodes"]
    assert flow["active"] is False and flow["settings"]["saveManualExecutions"] is False
    assert start["type"] == "n8n-nodes-base.manualTrigger"
    assert not any(
        t in json.dumps(flow) for t in ("credentials", "$env", "scheduleTrigger", "pinData")
    )
    assert request["retryOnFail"] is False
    params = request["parameters"]
    assert params["url"] == "http://127.0.0.1:8039/api/workflows/automation-occurrence"
    assert params["options"]["redirect"]["redirect"]["followRedirects"] is False
    assert params["genericAuthType"] == "httpHeaderAuth"
    body = json.loads(params["jsonBody"])
    assert body == event(saved)
    return body


def history(c):
    return c.get(ROOT).json()["runs"]


def qualify(app, grant, saved):
    from app.workbench.occurrences import eligible_fixture

    eligible_fixture(app, grant, saved["uid"], saved["version"])


def race(call, n=4):
    barrier = threading.Barrier(n)

    def one(i):
        barrier.wait(10)
        return call(i)

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


def retention(app, grant, lab, c, first, post, payload):
    from app.workbench import job_queue as q
    from app.workbench import jobs, worker
    from app.workbench import occurrences as occ
    from app.workbench.common import clock

    # Drive real R9 reservation, durable staging and claim/finish primitives in batches.
    # Use distinct ordinary no-op fixture resources. The victim is the real trigger job.
    with occ.member(app, grant):
        with app.state.sessions.begin() as s, q.locked(s, app) as book:
            pending, _ = q.reserve(s, book, "notifications", "pending-check", 1, {})
            held, _ = q.reserve(s, book, "executor", "held-check", 1, {})
            book["tasks"][held].update(status="held")

        def fill():
            with app.state.sessions.begin() as s, q.locked(s, app) as book:
                keys = []
                for i in range(len(book["tasks"]), 500):
                    key, new = q.reserve(
                        s, book, "notifications", "probe-" + str(i), 1, {"probe": i}
                    )
                    assert new
                    keys.append(key)
                return keys

        keys = fill()
        with app.state.sessions.begin() as s, q.locked(s, app) as book:
            for key in keys:
                t = q.get(book, key)
                assert "probe" in q.load(s, key, t)
                ticket = worker.claim(t, clock())
                assert worker.finish(t, ticket, "ok", clock())
                q.forget(s, key)
            assert len(book["tasks"]) == 500
        count = len(keys)
        for day in (12, 13, 14, 15, 18):
            lab.now = DUE.replace(day=day)
            r = post({**payload, "at": lab.now.isoformat()})
            done(c, r["job"])
            count += 1
        with app.state.sessions() as s:
            book = q.read(s, q.owner(app))
            assert len(book["tasks"]) == 500
            assert pending in book["tasks"] and book["tasks"][held]["status"] == "held"
            assert first["job"] not in book["tasks"]
        assert jobs.consume(app, first["job"], 1) == "obsolete"
        post(payload, 409)
        assert not any(r["id"] == first["run"] for r in history(c))
        print(
            "Pruned completed run. Stale ticket and old slot rejected. Pending and held retained.",
            count,
            "additional safe completions",
        )


def cutover(c, app, grant, lab, post):
    from app.workbench import automation_work, automations, jobs
    from app.workbench import occurrences as occ
    from fastapi import HTTPException

    before = created(c)
    qualify(app, grant, before)
    payload = event(before, lab.now)
    edit = dict(
        uid=before["uid"], version=2, name="Later review", rule=before["versions"][0]["rule"]
    )
    stamp = c.post(ROOT, json=dict(action="preview", **edit)).json()["stamp"]
    # Pause a transaction after the durable intent has been flushed, before commit.
    entered = threading.Event()
    release = threading.Event()
    original = automations.write

    def block(s, book):
        if book["rules"][before["uid"]].get("last") and not entered.is_set():
            s.flush()
            entered.set()
            assert release.wait(10)
        original(s, book)

    with patch.object(automations, "write", block), ThreadPoolExecutor(2) as pool:
        start = pool.submit(post, payload)
        assert entered.wait(10)
        change = pool.submit(c.post, ROOT, json=dict(action="save", stamp=stamp, **edit))
        release.set()
        first = start.result()
        updated = change.result().json()
    qualify(app, grant, updated)
    post(event(updated, lab.now), 409)
    assert len([r for r in history(c) if r["uid"] == before["uid"]]) == 1
    assert first["job"]
    deadline = time.monotonic() + 15
    while c.get(API + "/jobs/" + first["job"]).json()["status"] not in {"done", "failed"}:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    other = created(c)
    qualify(app, grant, other)
    payload = event(other, lab.now)
    # Server commits then the relay loses the acknowledgement before delivery.
    with patch.object(jobs, "relay", side_effect=HTTPException(503, "unknown")):
        post(payload, 503)
    received = post(payload)
    assert received["replay"]
    key = received["job"]
    assert c.get(API + "/jobs/" + key).json()["status"] == "queued"
    with occ.member(app, grant):
        from app.workbench import job_queue as queue
        from app.workbench.common import clock

        ticket, _ = queue.ticket(app, key, 1)
        assert ticket
        with app.state.sessions.begin() as s, queue.locked(s, app) as idx:
            queue.get(idx, key)["due"] = (clock() - timedelta(seconds=1)).isoformat()
        new = c.post(API + "/jobs/" + key + "/local")
        assert new.json()["status"] == "done"
        try:
            automation_work.advance(app, key, ticket[0], received["run"])
        except HTTPException:
            pass
        else:
            raise AssertionError("lost fence")
    assert len([r for r in history(c) if r["uid"] == other["uid"] and r.get("digest")]) == 1
    print("Cutover race, response loss, durable enqueue, explicit resume and stale fence passed.")


def verify(stack, private, net):
    from app.workbench import automations
    from app.workbench.samples import listing, seed
    from fastapi import HTTPException

    targets = [
        stack.enter_context(isolated(private, net, 45468 + i, "occ" + str(i))) for i in range(2)
    ]
    rows = [listing(0), listing(1)]
    host, tokens, apps = host_for(stack, targets, rows, net)
    app = apps[0]
    c = stack.enter_context(client(host, tokens[0]))
    other = stack.enter_context(client(host, tokens[1]))
    seed(c)
    lab, grant = bind(targets[0], app, tokens[0])
    _, different = bind(targets[1], apps[1], tokens[1])
    saved = created(c)
    payload = event(saved)
    with listener(app, grant) as post:
        post(payload, 403, {"X-Automation-Key": "bad"})
        post(payload, 403, {"Cookie": "cp_local=blocked"})
        post(payload, 403, {"Origin": "https://bad.invalid"})
        post({**payload, "steps": ["send"]}, 422)
        post(payload, 409)
        assert not history(c)
        qualify(app, grant, saved)
        post(payload, 409)
        lab.now = DUE
        post({**payload, "revision": 2}, 409)
        with listener(apps[1], different, 8040) as wrong:
            wrong(payload, 409)
        with patch.object(automations, "write", side_effect=HTTPException(409, "interrupted")):
            post(payload, 409)
        assert not history(c) and not c.get(API + "/jobs").json()["jobs"]
        results = race(
            lambda i: post(payload if i % 2 else {**payload, "at": "2027-01-08T08:00:00+05:30"})
        )
        assert len({v["run"] for v in results}) == 1 and sum(not v["replay"] for v in results) == 1
        first = results[0]
        replay = post(manual_payload(saved))
        assert replay == {**first, "replay": True}
        done(c, first["job"])
        runs = history(c)
        assert len(runs) == len(c.get(API + "/jobs").json()["jobs"]) == 1
        assert len(runs[0]["digest"]["shortlist"]) == 2 and runs[0]["steps"]["digest"] == "done"
        assert not history(other)
        grant.accounts.memberships.remove(grant.user)
        try:
            post(payload, 403)
        finally:
            grant.accounts.memberships.add(grant.user)
        lab.now = DUE + timedelta(days=1)
        post(event(saved, lab.now), 409)
        print("Inactive, wrong key, cookie, origin, wrong owner, revocation and weekend refused.")
        print("Rollback clean. Four concurrent authenticated requests, one run, job and digest.")
    # Close listener and rebuild ASGI host, sessions and worker binding around the same DB.
    host, tokens, apps = host_for(stack, targets, rows, net)
    app = apps[0]
    lab, grant = bind(targets[0], app, tokens[0], DUE)
    c = stack.enter_context(client(host, tokens[0]))
    with listener(app, grant) as post:
        assert post(payload) == dict(**{**first, "replay": True})
        lab.now = DUE.replace(day=11)
        monday = event(saved, lab.now)
        os.environ["CAREERPILOT_LOCAL_JOBS"] = "broker"
        with patch("app.workbench.jobs.worker.publish", side_effect=AssertionError) as broker:
            second = post(monday)
            done(c, second["job"])
            broker.assert_not_called()
        os.environ["CAREERPILOT_LOCAL_JOBS"] = "local"
        assert len(history(c)) == 2
        lab.now = DUE.replace(day=12) + timedelta(minutes=16)
        post(event(saved, DUE.replace(day=12)), 409)
        lab.now = DUE.replace(day=11)
        retention(app, grant, lab, c, first, post, payload)
        latest = event(saved, lab.now)
        p = c.post(ROOT, json=dict(action="pause", uid=saved["uid"], version=2))
        assert p.json()["status"] == "paused"
        post(latest, 409)
        res = c.post(ROOT, json=dict(action="resume", uid=saved["uid"], version=3)).json()
        assert res["status"] == "inactive"
        post(latest, 409)
        newer = created(c, uid=saved["uid"], version=4)
        qualify(app, grant, newer)
        post(latest, 409)
        post(event(newer, lab.now), 409)
        manual = created(c)
        rehearsal = event(manual, lab.now)
        m = c.post(ROOT + "/simulate", json=rehearsal).json()
        done(c, m["job"])
        post(rehearsal, 409)
        qualify(app, grant, manual)
        live = post(rehearsal)
        assert m["run"] != live["run"]
        done(c, live["job"])
        assert len([r for r in history(c) if r["uid"] == manual["uid"]]) == 2
        cutover(c, app, grant, lab, post)
        assert not lab.transport.calls
        print(
            "Restart replay, scoped broker fallback, late denial, pause, cutover and manual passed."
        )


def main():
    private = initialize()
    os.environ["CAREERPILOT_AUTOMATIONS"] = "1"
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "local"
    net = []
    with ExitStack() as stack:
        verify(stack, private, net)
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
