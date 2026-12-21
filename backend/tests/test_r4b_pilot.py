"""Offline R4B regressions against the authenticated workspace and disposable DB."""

# ruff: noqa: F401,F811
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import httpx
import pytest
from app.adapters.standing import PublicRun
from app.workbench import freehire_pilot as fh
from app.workbench.boards import BoardAccess, Request, reserve, slot
from fastapi.testclient import TestClient
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import ORIGIN, profiles
from test_r4a_boards import greenhouse, isolated, refresh, source, version, watch, wire

pytestmark = pytest.mark.integration


def test_greenhouse_missing_total_is_not_complete(wire):
    payload = greenhouse()
    del payload["meta"]
    result = wire.run(payload)
    assert result["coverage"] == "unknown"
    assert result["inserted"] == 1 and result["status"] == "partial"
    assert wire.status()["boards"][0]["lastSuccess"] is None


def test_journal_preflight_before_http(wire, connected, tmp_path):
    root = tmp_path / "unavailable"
    root.write_bytes(b"not a directory")
    connected.app.state.assistant.root = root
    response = refresh(connected)
    assert not wire.calls
    assert response.json()["error"] == "journal_unavailable"
    assert wire.status()["boards"][0]["status"] == "failed"


ROW = dict(
    company="Lab",
    public_slug="lab",
    title="Python Backend Internship",
    source="Example upstream",
    description="Python",
)


def configure(wire, handler=None):
    wire.get = lambda req: httpx.Response(200, json={"data": [ROW]})
    wire.access = BoardAccess.recorded(
        [fh.candidate(True)],
        handler or wire,
        clock=lambda: wire.now,
        pilot=fh.rehearsal("operator"),
    )
    wire.client.app.state.boards = wire.access
    return wire.access


def launch(wire, client=None):
    return refresh(client or wire.client, fh.ID, wire.access.pilot.operation)


@pytest.mark.parametrize(
    "meta",
    [
        None,
        {},
        {"total": "1"},
        {"total": True},
        {"total": 1.0},
        {"total": 1, "relation": "gte"},
        {"total": {"value": 1, "relation": "gte"}},
    ],
)
def test_unconfirmed_greenhouse_count(wire, meta):
    result = wire.run(dict(greenhouse(), meta=meta))
    assert result["coverage"] == "unknown" and result["responseCoverage"] == "parsed"
    assert result["valid"] == result["qualifying"] == 1


def test_greenhouse_disagreement(wire):
    result = wire.run(dict(greenhouse(), meta=dict(total=9)))
    assert result["status"] == "failed" and result["coverage"] != "complete"


def test_candidate_and_receipt(tmp_path, monkeypatch):
    receipt = tmp_path / "synthetic.used"
    monkeypatch.setattr(fh, "RECEIPT", receipt)
    live = fh.candidate(False)
    assert live.max_requests == 1 and live.page_size == 25 and live.countries == "in"
    assert (
        live.timeout_seconds == 10
        and live.max_response_bytes == 2097152
        and live.max_run_seconds == 60
    )
    assert fh.urls(live) == [fh.SEARCH]
    approval = fh.proposal(False)
    no_grant = BoardAccess([live], enabled=True, permitted=[fh.ID])
    assert no_grant.reason(live) == "dedicated_session_required"
    for owner, token in [("operator", approval), ("one", ""), ("one", fh.proposal(True))]:
        with pytest.raises(ValueError):
            fh.consume_once(owner, token)
    assert not receipt.exists()
    permit = fh.consume_once("one", approval)
    with pytest.raises(FileExistsError):
        fh.consume_once("two", approval)
    assert not permit.reason(live, False)
    assert replace(permit, owner="two").reason(live, False)
    assert fh.rehearsal("one").reason(live, False)
    assert permit.reason(fh.candidate(True), True)
    assert permit.reason(live.model_copy(update={"max_requests": 2}), False)
    permit.flag_uncertain(2)
    assert receipt.read_text().splitlines() == [permit.operation, "review_required attempts=2"]
    assert permit.reason(live, False)
    receipt.write_text("changed")
    assert permit.reason(live, False)


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "revoked",
        "expired",
        "query",
        "purpose",
        "operation",
        "source",
        "owner",
        "unknown",
        "disabled",
        "no_permit",
        "unwritable",
        "attempt",
    ],
)
def test_pilot_controls_before_requests(wire, connected, monkeypatch, tmp_path, problem):
    access = configure(wire)
    obj = access.sources[fh.ID]
    if problem == "missing":
        obj.permission_reference = None
    elif problem == "unknown":
        obj.permission_reference = "arbitrary"
    elif problem == "query":
        obj.search_query = "intern"
    elif problem == "owner":
        access.pilot = fh.rehearsal("other")
    elif problem == "disabled":
        access.enabled = False
    elif problem == "no_permit":
        access.permitted = frozenset()
    elif problem == "unwritable":
        root = tmp_path / "file"
        root.touch()
        connected.app.state.assistant.root = root
    elif problem == "attempt":
        assert refresh(connected, fh.ID).status_code == 409
        assert not wire.calls
        return
    else:
        changes = {"expired": {"expires": "2000-01-01"}, "revoked": {"revoked": True}}
        monkeypatch.setitem(
            fh.REVIEWS,
            fh.REFERENCE,
            replace(fh.Review(), **changes.get(problem, {problem: "other"})),
        )
    response = launch(wire)
    if problem == "unwritable":
        assert response.json()["error"] == "journal_unavailable"
    else:
        assert response.status_code in (403, 409)
    assert not wire.calls


@pytest.mark.parametrize(
    "robots",
    [
        "User-agent: *\nDisallow: /",
        "User-agent: *\nDisallow: /api/v1/agent/jobs/search?",
        "User-agent: unknown\nAllow: /",
        "User-agent: *",
        "unknown",
        "User-agent: *\nAllow: /\nUnparseable",
        "User-agent: *\nAllow: /\nCrawl-delay: 55",
        "timeout",
        "mime",
        "denied",
        "oversize",
    ],
)
def test_robots_failure_spends_pilot(wire, robots):
    def respond(req):
        reply = wire(req)
        if robots == "timeout":
            raise httpx.ReadTimeout("synthetic")
        if robots == "mime":
            return httpx.Response(200, json={})
        if robots == "denied":
            return httpx.Response(403)
        if robots == "oversize":
            return httpx.Response(200, text="x", headers={"content-length": "2097153"})
        return reply

    wire.robots = robots
    configure(wire, respond)
    result = launch(wire).json()
    assert result["attempts"] == 1 and result["requests"] == 0 and result["failed"]
    wire.now += 3600
    assert launch(wire).json()["replayed"] and not wire.status()["boards"][0]["canRefresh"]
    assert wire.calls == [fh.ROBOTS]


@pytest.mark.parametrize(
    "problem",
    [
        "429",
        "redirect",
        "timeout",
        "utf8",
        "mime",
        "ignored",
        "missing",
        "invalid",
        "oversize",
        "overcount",
    ],
)
def test_listing_failure_no_retries(wire, problem):
    configure(wire)

    def respond(req):
        if problem == "timeout":
            raise httpx.ReadTimeout("synthetic")
        return {
            "429": httpx.Response(429, headers={"Retry-After": "180"}),
            "redirect": httpx.Response(302, headers={"location": "https://example.invalid/"}),
            "mime": httpx.Response(200, text="unexpected"),
            "utf8": httpx.Response(
                200, content=b"\xff", headers={"content-type": "application/json"}
            ),
            "ignored": httpx.Response(
                200, json=dict(data=[ROW], meta=dict(ignored_params=["countries"]))
            ),
            "missing": httpx.Response(200, json={}),
            "invalid": httpx.Response(200, json={"data": [{"title": "Intern"}]}),
            "oversize": httpx.Response(200, json={}, headers={"content-length": "2097153"}),
            "overcount": httpx.Response(200, json={"data": [ROW] * 26}),
        }[problem]

    wire.get = respond
    result = launch(wire).json()
    assert result["status"] == "failed" and result["attempts"] == 2 and result["requests"] == 1
    assert not wire.view()["total"] and not wire.status()["notifications"]
    assert launch(wire).json()["replayed"]
    assert wire.calls == [fh.ROBOTS, fh.SEARCH]


@pytest.mark.parametrize(
    "rows,meta,valid,count,total_status",
    [
        ([], {"total": 0}, 0, 0, "reported"),
        ([dict(ROW, title="Backend manager")], {}, 1, 0, "unknown"),
        ([ROW, {}], {"total": 1}, 1, 1, "inconsistent"),
        ([ROW], {"total": "10+"}, 1, 1, "unknown"),
        ([ROW], {"total": 1, "relation": "gte"}, 1, 1, "unconfirmed"),
        ([dict(ROW, public_slug=f"s{i}") for i in range(25)], {"total": 39}, 25, 25, "reported"),
    ],
    ids=["empty", "zero-internships", "partial", "string", "lower-bound", "full-page"],
)
def test_sample_counts(wire, rows, meta, valid, count, total_status):
    configure(wire)
    wire.get = lambda req: httpx.Response(200, json=dict(data=rows, meta=meta))
    result = launch(wire).json()
    assert result["coverage"] == "bounded_search" and result["received"] == len(rows)
    assert result["valid"] == valid and result["qualifying"] == count
    assert result["skipped"] == len(rows) - valid and result["totalStatus"] == total_status
    assert result["status"] == ("partial" if result["skipped"] else "sample")
    assert wire.status()["boards"][0]["lastSuccess"] is None
    if not count:
        assert not wire.view()["total"]
    assert wire.calls == [fh.ROBOTS, fh.SEARCH]


def test_view_chat_and_replay(wire, connected):
    watch(connected)
    access = configure(wire)
    assert wire.status()["boards"][0]["launchOperation"] == access.pilot.operation
    assert not wire.view()["total"] and not wire.calls
    assert launch(wire).json()["newAlerts"] == 1
    view = wire.view()
    role = view["roles"][0]
    assert role["source"] == "freehire" and role["upstream"] == ROW["source"]
    assert not role["employerUrlProvided"] and not role["boardLink"]
    assert "verify with employer" in role["route"]
    asked = connected.post(
        ROOT + "/assistant",
        json=dict(**version(view), thread="synthetic-thread-000", text="Find Python internships"),
    )
    assert asked.is_success, asked.text
    turn = connected.get(ROOT + "/assistant").json()["turns"][-1]
    assert turn["roleKeys"] == [role["id"]] and "sample" in str(turn)
    wire.now += 180
    configure(wire)
    assert launch(wire).json()["replayed"]
    assert refresh(connected, fh.ID).status_code == 409
    assert not wire.status()["boards"][0]["canRefresh"]
    assert len(wire.status()["notifications"]) == 1 and wire.calls == [fh.ROBOTS, fh.SEARCH]


def test_duplicate_during_request(wire, connected):
    configure(wire)
    entered, release = Event(), Event()

    def slow(req):
        entered.set()
        assert release.wait(20)
        return httpx.Response(200, json=dict(data=[ROW]))

    wire.get = slow
    with (
        TestClient(
            connected.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, cookies=connected.cookies
        ) as other,
        ThreadPoolExecutor() as pool,
    ):
        task = pool.submit(launch, wire)
        try:
            assert entered.wait(10)
            assert launch(wire, other).json()["status"] == "running"
            assert refresh(other, fh.ID).status_code == 409
        finally:
            release.set()
        assert task.result().json()["inserted"] == 1
    assert wire.calls == [fh.ROBOTS, fh.SEARCH]


def test_interrupted_lease_no_restart(wire, connected):
    access = configure(wire)
    reserve(
        connected.app,
        Request(source=fh.ID, operation=access.pilot.operation),
        access.sources[fh.ID],
    )
    wire.now += 1000
    configure(wire)
    assert launch(wire).json()["status"] == "interrupted"
    assert not wire.status()["boards"][0]["canRefresh"] and not wire.calls


def test_short_journal_and_prior_denial(wire, connected, tmp_path):
    root = tmp_path / ("d" * max(1, 187 - len(str(tmp_path))))
    access = configure(wire)
    old = root / "board-reads" / slot(access.sources[fh.ID])
    assert len(str(old / ("x" * 36) / "journal.json")) >= 260
    connected.app.state.assistant.root = root
    assert launch(wire).json()["status"] == "sample"
    [journal] = (root / "br").glob("*.json")
    assert len(str(journal)) < 260
    evidence = json.loads(journal.read_bytes())
    assert [r["status"] for r in evidence["requests"]] == [200, 200]
    assert evidence["operation"] == access.pilot.operation
    assert not list(journal.parent.glob("*.tmp"))
    wire.configure(source())
    former = root / "board-reads" / slot(wire.access.sources["lab"])
    former.mkdir(parents=True)
    (former / "access_blocks.json").write_text(
        json.dumps({"https://boards-api.greenhouse.io/robots.txt": {"reason": "previous"}})
    )
    assert refresh(connected).json()["failed"]
    assert wire.calls == [fh.ROBOTS, fh.SEARCH]


@pytest.mark.parametrize("fail_at", [2, 4, 6])
def test_journal_atomic_update_required(wire, connected, monkeypatch, fail_at):
    configure(wire)
    original = PublicRun.save
    saves = 0

    def save(self):
        nonlocal saves
        saves += 1
        if saves == fail_at:
            raise PermissionError("write denied")
        original(self)

    monkeypatch.setattr(PublicRun, "save", save)
    result = launch(wire).json()
    assert result["error"] == ("journal_unavailable" if fail_at == 2 else "journal_review_required")
    assert result["attempts"] == fail_at // 2 - 1
    [path] = (connected.app.state.assistant.root / "br").glob("*.json")
    requests = json.loads(path.read_bytes())["requests"]
    assert not requests if fail_at == 2 else requests[-1]["status"] == "intent"
    assert launch(wire).json()["replayed"] and len(wire.calls) == result["attempts"]


def test_freehire_failure_retains_prior_sample(wire):
    wire.configure(source("freehire", "feed"))
    assert wire.run(dict(data=[ROW]), "feed")["status"] == "sample"
    key = wire.view()["roles"][0]["id"]
    assert wire.run({"data": None}, "feed")["failed"]
    prior = wire.view()["roles"][0]
    assert prior["id"] == key and prior["freshness"] == "Stale capture"
    assert len(wire.calls) == 4


@pytest.mark.parametrize(
    "payload,expected",
    [({"data": []}, "sample"), ({"data": [ROW, {}]}, "partial"), ({"error": True}, "failed")],
)
def test_assistant_preserves_scope(wire, connected, payload, expected):
    configure(wire)
    wire.get = lambda request: httpx.Response(200, json=payload)
    assert launch(wire).json()["status"] == expected
    asked = connected.post(
        ROOT + "/assistant",
        json=dict(
            **version(wire.view()), thread="synthetic-thread-000", text="Find Python internships"
        ),
    )
    assert asked.is_success
    turn = connected.get(ROOT + "/assistant").json()["turns"][-1]
    assert expected in str(turn).lower()
    assert len(wire.calls) == 2
