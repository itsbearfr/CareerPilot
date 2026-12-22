"""Durable local work uses the same reviewed inputs and never adds send authority."""

# ruff: noqa: F401,F811
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

pytestmark = pytest.mark.integration
JOBS = ROOT + "/jobs"


def prepare(c, title="Synthetic data intern"):
    batch = dict(
        source="manual",
        board="demo",
        jobs=[
            dict(
                company="Fictional lab",
                title=title,
                external_id="record-01",
                application_url="https://example.invalid/job",
            )
        ],
    )
    data = dict(version=c.get(ROOT).json()["version"], batch=batch)
    data["confirm"] = c.post(ROOT + "/sources", json=data).json()["fingerprint"]
    return data


def submit(c, kind, data):
    res = c.post(JOBS + "/" + kind, json=data)
    assert res.status_code == 200, res.text[:90]
    return res.json()


def test_legacy_disabled_and_no_execution(connected, monkeypatch):
    c = connected
    monkeypatch.delenv("CAREERPILOT_LOCAL_JOBS", raising=False)
    data = prepare(c)
    assert c.get(JOBS).json()["mode"] == "disabled"
    assert c.post(JOBS + "/discovery", json=data).status_code == 404
    assert c.post(ROOT + "/sources", json=data).json() == {"confirmed": True}
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "inline")
    assert (
        c.post(
            JOBS + "/executor",
            json=dict(
                key="review-" + "a" * 20,
                action="simulate",
                revision=1,
                binding="a" * 64,
                operation="o" * 20,
                version=2,
            ),
        ).status_code
        == 403
    )
    assert c.get(JOBS).json()["jobs"] == []


def test_duplicate_capture_and_digest(connected, monkeypatch):
    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "inline")
    data = prepare(c)
    assert c.post(JOBS + "/discovery", json={**data, "confirm": "changed"}).status_code == 409
    job = submit(c, "discovery", data)
    assert job["status"] == "done" and job["progress"] == 100
    assert submit(c, "discovery", data)["id"] == job["id"]
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1
    notice = dict(snapshot=c.get(JOBS).json()["snapshot"])
    first = submit(c, "notifications", notice)
    assert first["summary"] == {"new": 1}
    assert submit(c, "notifications", notice)["id"] == first["id"]
    assert len(c.get(JOBS).json()["jobs"]) == 2
    assert "Fictional lab" not in c.get(JOBS).text


class Bus:
    def __init__(self):
        self.sent = []

    def apply_async(self, **kw):
        self.sent.append(kw)


@pytest.fixture
def queued(connected, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "broker")
    c = connected
    c.app.state.job_publisher = Bus()
    return c


def test_competing_consumers_and_replay(queued):
    from app.workbench import jobs

    c = queued
    data = prepare(c)
    job = submit(c, "discovery", data)
    assert job["status"] == "queued"
    assert submit(c, "discovery", data) == job
    [msg] = c.app.state.job_publisher.sent
    assert msg == dict(args=(job["id"], data["version"]), task_id=job["id"], queue="discovery")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: jobs.consume(c.app, *msg["args"]), range(2)))
    assert jobs.consume(c.app, *msg["args"]) == "done"
    [record] = c.get(JOBS).json()["jobs"]
    assert record["attempts"] == 1 and record["status"] == "done"
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1


@pytest.fixture
def ticks(monkeypatch):
    from datetime import UTC, datetime

    from app.workbench import job_queue, job_work, jobs

    now = [datetime(2026, 12, 23, 10, tzinfo=UTC)]
    for module in [jobs, job_queue, job_work]:
        monkeypatch.setattr(module, "clock", lambda: now[0])

    def advance(seconds):
        from datetime import timedelta

        now[0] += timedelta(seconds=seconds)

    return advance


def test_ambiguous_publish_falls_back_without_duplicate(queued, monkeypatch):
    from app.workbench import jobs

    c = queued
    bus = c.app.state.job_publisher

    def lost(**message):
        bus.sent.append(message)
        raise TimeoutError("Synthetic private sentinel")

    monkeypatch.setattr(bus, "apply_async", lost)
    job = submit(c, "discovery", prepare(c))
    assert job["status"] == "done"
    assert c.get(JOBS).json()["broker"] == "degraded"
    assert c.get(ROOT + "/health").json()["broker"] == "degraded"
    assert jobs.consume(c.app, *bus.sent[0]["args"]) == "done"
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1
    assert "sentinel" not in c.get(JOBS).text


def test_staged_before_publish_and_lost_message(queued, ticks):
    from app.workbench import discovery, job_work, jobs

    c = queued
    data = prepare(c)
    key, created = job_work.stage(c.app, "discovery", discovery.Review(**data))
    assert created
    path = JOBS + "/" + key
    assert c.get(path).json()["resumable"]
    assert c.post(path + "/resume").json()["delivery"] == "broker"
    assert not c.post(path + "/resume").json()["resumable"]
    ticks(31)
    assert c.post(path + "/resume").json()["status"] == "queued"
    a, b = c.app.state.job_publisher.sent
    assert a == b
    assert jobs.consume(c.app, key, data["version"] + 1) == "obsolete"
    assert jobs.consume(c.app, *b["args"]) == "done"
    assert jobs.consume(c.app, *a["args"]) == "done"
    assert c.get(path).json()["attempts"] == 1


def test_crash_fences_stale_completion(queued, ticks):
    from app.workbench import job_queue, job_work, jobs
    from fastapi import HTTPException

    c = queued
    body = prepare(c)
    rec = submit(c, "discovery", body)
    ref = (rec["id"], body["version"])
    ticket, _ = job_queue.ticket(c.app, *ref)
    assert jobs.consume(c.app, *ref) == "working"
    ticks(61)
    assert c.get(JOBS + "/" + ref[0]).json()["resumable"]
    assert jobs.consume(c.app, *ref) == "done"
    with pytest.raises(HTTPException):
        with c.app.state.sessions.begin() as s:
            job_queue.complete(s, c.app, ref[0], ticket[0])
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1
    assert c.get(JOBS + "/" + ref[0]).json()["attempts"] == 2


@pytest.mark.parametrize("interrupt", ["cancel", "expire", "disable"])
def test_fence_at_domain_commit(queued, monkeypatch, ticks, interrupt):
    from app.workbench import discovery, job_queue, jobs

    c = queued
    original = discovery.ingest
    job = submit(c, "discovery", prepare(c))
    path = JOBS + "/" + job["id"]

    def interrupted(*args):
        original(*args)
        if interrupt == "cancel":
            job_queue.cancel(c.app, job["id"])
        elif interrupt == "expire":
            ticks(61)
        else:
            monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "disabled")

    monkeypatch.setattr(discovery, "ingest", interrupted)
    assert jobs.consume(c.app, *c.app.state.job_publisher.sent[0]["args"]) != "done"
    assert not c.get(ROOT + "/sources").json()["notices"]
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "broker")
    record = c.get(path).json()
    if interrupt == "cancel":
        assert record["status"] == "cancelled"
        assert c.post(path + "/resume").json()["status"] == "cancelled"
    elif interrupt == "expire":
        assert record["resumable"]
    else:
        assert record["status"] != "done"


def test_safe_transient_backoff_exhaustion(queued, ticks, monkeypatch):
    from app.workbench import job_work, jobs

    c = queued

    def fail(*args):
        raise TimeoutError("Synthetic private sentinel")

    monkeypatch.setattr(job_work, "execute", fail)
    task = submit(c, "discovery", prepare(c))
    path = JOBS + "/" + task["id"]
    msg = c.app.state.job_publisher.sent[0]["args"]
    for expected in (1, 2, 3):
        jobs.consume(c.app, *msg)
        jobs.consume(c.app, *msg)
        result = c.get(path).json()
        assert result["attempts"] == expected
        assert not result["resumable"]
        assert "sentinel" not in str(result)
        ticks(10)
    assert result["status"] == "failed"
    assert c.post(path + "/resume").json()["status"] == "failed"
    assert not c.get(ROOT + "/sources").json()["notices"]


def test_poison_and_stale_capture(queued):
    from app.repositories.planning import PlanningState
    from app.workbench import job_queue, jobs

    c = queued
    body = prepare(c)
    poisoned = submit(c, "discovery", body)
    submit(c, "discovery", prepare(c, "Another example"))
    with c.app.state.sessions.begin() as s:
        entry = s.get(PlanningState, job_queue.pending(poisoned["id"]))
        entry.data = {**entry.data, "request": {"token": "synthetic-private-sentinel"}}
    c.post(ROOT + "/sources", json=body).raise_for_status()
    for msg in c.app.state.job_publisher.sent:
        assert jobs.consume(c.app, *msg["args"]) == "failed"
    assert "sentinel" not in c.get(JOBS).text
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1
    for name in ("xyz", [], None):
        assert jobs.consume(c.app, name, 1) == "invalid"


def test_digests_incremental_and_no_repeat(connected, monkeypatch):
    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "inline")

    def digest():
        return submit(c, "notifications", dict(snapshot=c.get(JOBS).json()["snapshot"]))

    submit(c, "discovery", prepare(c))
    assert digest()["summary"] == {"new": 1}
    assert c.get(JOBS).json()["unread"] == 0
    submit(c, "discovery", prepare(c, "Edited title"))
    assert digest()["summary"] == {"changed": 1}
    assert c.get(JOBS).json()["unread"] == 0


def test_same_queue_busy_and_cancel(queued, ticks):
    from app.workbench import job_queue, jobs

    c = queued
    a = submit(c, "discovery", prepare(c))
    b = submit(c, "discovery", prepare(c, "New listing"))
    first, second = c.app.state.job_publisher.sent
    job_queue.ticket(c.app, *first["args"])
    assert jobs.consume(c.app, *second["args"]) == "queued"
    assert c.get(JOBS + "/" + b["id"]).json()["error"] == "queue_busy"
    assert c.post(JOBS + "/" + a["id"] + "/cancel").json()["status"] == "cancelled"
    ticks(3)
    assert jobs.consume(c.app, *second["args"]) == "done"
    assert jobs.consume(c.app, *first["args"]) == "cancelled"


def test_document_export_and_exact_download(connected, tmp_path, monkeypatch):
    from hashlib import sha256

    from test_r8_exports import EXPORT, setup

    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "inline")
    item = setup(c, tmp_path)
    body = dict(version=item["id"], binding=item["page"]["binding"])
    job = submit(c, "documents", body)
    assert job["status"] == "done"
    assert submit(c, "documents", body)["id"] == job["id"]
    [entry] = c.get(EXPORT).json()["versions"]
    for fmt, meta in entry["files"].items():
        raw = c.get(EXPORT + "/" + item["id"] + "/" + fmt).content
        assert sha256(raw).hexdigest() == meta["sha256"]
    assert c.post(JOBS + "/documents", json={**body, "binding": "a" * 64}).status_code == 409


def test_lost_broker_message_can_finish_locally(queued, ticks):
    from app.workbench import jobs

    c = queued
    job = submit(c, "discovery", prepare(c))
    path = JOBS + "/" + job["id"] + "/local"
    assert not c.post(path).json()["resumable"]
    assert not c.get(ROOT + "/sources").json()["notices"]
    ticks(31)
    assert c.post(path).json()["status"] == "done"
    assert c.get(JOBS).json()["broker"] == "degraded"
    [msg] = c.app.state.job_publisher.sent
    assert jobs.consume(c.app, *msg["args"]) == "done"
    assert len(c.get(ROOT + "/sources").json()["notices"]) == 1


def test_final_lease_and_interrupted_publisher(queued, ticks):
    from app.repositories.planning import PlanningState
    from app.workbench import job_queue

    c = queued
    rec = submit(c, "discovery", prepare(c))
    args = c.app.state.job_publisher.sent[0]["args"]
    for i in (1, 2, 3):
        ticket, _ = job_queue.ticket(c.app, *args)
        assert ticket[0] == i
        ticks(61)
    path = JOBS + "/" + rec["id"]
    assert c.get(path).json()["error"] == "timeout"
    assert c.post(path + "/resume").json()["status"] == "failed"
    with c.app.state.sessions() as s:
        assert not s.get(PlanningState, job_queue.pending(rec["id"]))
    assert not c.get(ROOT + "/sources").json()["notices"]


def test_export_cancelled_before_publish(connected, tmp_path, monkeypatch):
    from app.workbench import exports, job_queue, job_work, jobs
    from test_r8_exports import EXPORT, setup

    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "inline")
    item = setup(c, tmp_path)
    req = exports.Publish(version=item["id"], binding=item["page"]["binding"])
    key, _ = job_work.stage(c.app, "documents", req)
    render = exports.formats.render

    def interrupted(blocks):
        result = render(blocks)
        job_queue.cancel(c.app, key)
        return result

    monkeypatch.setattr(exports.formats, "render", interrupted)
    assert jobs.relay(c.app, key)["status"] == "cancelled"
    assert not c.get(EXPORT).json()["versions"]
    assert c.get(EXPORT + "/" + item["id"] + "/pdf").status_code == 409


def test_no_adoption_by_unbound_worker(connected, monkeypatch, tmp_path):
    from app.workbench import exports, job_work, jobs
    from app.workbench.local_worker import verify
    from sqlalchemy.engine import make_url
    from test_r8_exports import setup

    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "broker")
    item = setup(c, tmp_path)
    key, _ = job_work.stage(
        c.app, "documents", exports.Publish(version=item["id"], binding=item["page"]["binding"])
    )
    assert jobs.consume(c.app, key, item["number"], standalone=True) == "obsolete"
    assert jobs.status(c.app, key)["attempts"] == 0
    for host in ("external.invalid", "localhost", "inventory-broker"):
        with pytest.raises(ValueError):
            verify(make_url("postgresql+psycopg://phase0_test@" + host + "/careerpilot_test"))
