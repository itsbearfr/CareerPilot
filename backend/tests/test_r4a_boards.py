"""Only synthetic provider transports and disposable PostgreSQL."""
# ruff: noqa: F401,F811

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import httpx
import pytest
from app.core.config import SourceConfig
from app.models import DiscoveryRun, Job
from app.workbench.boards import BoardAccess, Request, offline_boards, reserve
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import ORIGIN, profiles

pytestmark = pytest.mark.integration


def greenhouse(**changes):
    return dict(
        jobs=[
            dict(
                {
                    "id": 17,
                    "title": "Python Backend Internship",
                    "content": "<b>Python</b><script>hidden</script> engineering",
                    "absolute_url": "https://job-boards.greenhouse.io/lab/jobs/17",
                },
                **changes,
            )
        ],
        meta={"total": 1},
    )


def test_connected_greenhouse(connected):
    calls = []

    def provider(request):
        assert request.method == "GET"
        assert (
            not request.content
            and "cookie" not in request.headers
            and "authorization" not in request.headers
        )
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(200, json=greenhouse())

    connected.app.state.catalog = []
    assert connected.get(ROOT).json()["total"] == 0
    sources = connected.get(ROOT + "/boards")
    assert sources.status_code == 200
    assert calls == []
    connected.app.state.boards = BoardAccess.recorded(
        [SourceConfig(adapter="greenhouse", id="lab", board="lab", company="Lab")], provider
    )
    assert connected.put(
        ROOT + "/watch", json=dict(version=1, company="Lab", enabled=True)
    ).is_success
    result = refresh(connected)
    assert result.status_code == 200, result.text
    assert calls == [
        "https://boards-api.greenhouse.io/robots.txt",
        "https://boards-api.greenhouse.io/v1/boards/lab/jobs?content=true",
    ]
    assert result.json()["inserted"] == 1
    view = connected.get(ROOT).json()
    assert view["total"] == 1 and view["roles"][0]["source"] == "greenhouse"
    assert view["roles"][0]["summary"] == "Python engineering"
    assert len(connected.get(ROOT + "/boards").json()["notifications"]) == 1


def refresh(client, source="lab", operation=None):
    return client.post(
        ROOT + "/boards/refresh", json=dict(source=source, operation=operation or str(uuid4()))
    )


def source(adapter="greenhouse", name="lab", **config):
    return SourceConfig(adapter=adapter, id=name, board=name, company="Lab", **config)


class Wire:
    def __init__(self, client):
        self.client = client
        self.now = 1800000000
        self.calls = []
        self.robots = "User-agent: *\nAllow: /"
        self.get = lambda request: httpx.Response(200, json=greenhouse())
        self.configure(source())

    def configure(self, *sources):
        self.access = BoardAccess.recorded(sources, self, clock=lambda: self.now)
        self.client.app.state.boards = self.access

    def __call__(self, request):
        assert request.method == "GET" and not request.content
        assert set(request.headers) <= {"accept-encoding", "host"}
        self.calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        return self.get(request)

    def run(self, payload, name="lab"):
        self.now += 61
        self.get = lambda request: httpx.Response(200, json=payload)
        response = refresh(self.client, name)
        assert response.status_code == 200, response.text
        return response.json()

    def status(self):
        return self.client.get(ROOT + "/boards").json()

    def view(self):
        return self.client.get(ROOT).json()


@pytest.fixture(autouse=True)
def isolated(connected, tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("Unexpected live network access")

    monkeypatch.setattr("app.browser.passive.public_addresses", deny)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", deny)
    connected.app.state.catalog = []
    connected.app.state.assistant.root = tmp_path / "documents"
    with connected.app.state.sessions.begin() as s:
        assert s.execute(
            text(
                "select current_database(), shobj_description(oid,'pg_database') "
                "from pg_database where datname=current_database()"
            )
        ).one() == ("careerpilot_test", "careerpilot-phase0-disposable")
        s.execute(text("TRUNCATE jobs, discovery_runs"))


@pytest.fixture
def wire(connected):
    return Wire(connected)


def watch(client):
    assert client.put(ROOT + "/watch", json=dict(version=1, company="Lab", enabled=True)).is_success


def version(view):
    return dict(version=view["version"], profileVersion=view["profileVersion"])


def test_repeat_change_saved_chat_and_omission(wire, connected):
    watch(connected)
    new = wire.run(greenhouse(first_published="2026-02-11T00:00:00Z"))
    assert new["newAlerts"] == 1
    view = wire.view()
    key = view["roles"][0]["id"]
    assert view["roles"][0]["publishedAt"].startswith("2026-02-11")
    with connected.app.state.sessions() as s:
        first = s.scalar(select(Job)).discovered_at
    assert (
        connected.post(ROOT + "/search", json=dict(**version(view), text="Python")).json()["items"][
            0
        ]["id"]
        == key
    )
    asked = connected.post(
        ROOT + "/assistant",
        json=dict(**version(view), thread="synthetic-thread-000", text="Find Python internships"),
    )
    assert asked.is_success, asked.text
    turn = connected.get(ROOT + "/assistant").json()["turns"][-1]
    assert turn["roleKeys"] == [key], turn
    assert connected.put(
        ROOT + "/bookmark", json=dict(**version(wire.view()), key=key, saved=True)
    ).is_success
    assert len(wire.calls) == 2
    again = wire.run(greenhouse(first_published="2026-02-11T00:00:00Z"))
    assert (
        again["unchanged"] == again["existing"] == 1
        and not again["changed"]
        and not again["newAlerts"]
    )
    payload = greenhouse(
        first_published="2026-02-11T00:00:00Z", application_deadline="2099-10-01T00:00:00Z"
    )
    assert wire.run(payload)["changed"] == 1
    assert wire.run(payload)["changed"] == 0
    assert wire.view()["roles"][0]["due"].startswith("2099-10-01")
    empty = wire.run({"jobs": [], "meta": {"total": 0}})
    assert empty["status"] == "succeeded" and empty["received"] == empty["closed"] == 0
    assert wire.view()["saved"] == [key] and wire.view()["total"] == 1
    assert len(wire.status()["notifications"]) == 1
    with connected.app.state.sessions() as s:
        job = s.scalar(select(Job))
        assert job.discovered_at == first < job.last_seen_at and job.is_fixture
        runs = s.scalars(select(DiscoveryRun)).all()
        assert len(runs) == 5 and all(r.mode == "fixture" for r in runs)
        assert sum(r.counts["changes"]["changed"] for r in runs) == 1


@pytest.mark.parametrize(
    "issue,expected",
    [
        ("timeout", "source_timeout"),
        ("large", "response_too_large"),
        ("429", "http_429"),
        ("malformed", "invalid_json"),
        ("total", "incomplete_payload"),
        ("missing", "all_records_invalid"),
        ("redirect", "http_302"),
        ("robots", "robots_disallowed"),
        ("missing_board", "http_404"),
    ],
)
def test_failure_retains_snapshot(wire, connected, issue, expected):
    wire.run(greenhouse())
    before = wire.status()["boards"][0]
    wire.now += 61

    def failed(request):
        if issue == "timeout":
            raise httpx.ReadTimeout("synthetic")
        return {
            "large": httpx.Response(200, json={}, headers={"Content-Length": "2097153"}),
            "429": httpx.Response(429, headers={"retry-after": "240"}),
            "malformed": httpx.Response(
                200, content=b"{", headers={"content-type": "application/json"}
            ),
            "total": httpx.Response(200, json={"jobs": [], "meta": {"total": 9}}),
            "missing": httpx.Response(200, json={"jobs": [{"id": 1}]}),
            "redirect": httpx.Response(302, headers={"location": "https://unapproved.invalid"}),
            "missing_board": httpx.Response(404),
        }[issue]

    if issue == "robots":
        wire.robots = "User-agent: *\nDisallow: /"
    wire.get = failed
    result = refresh(connected).json()
    assert result["status"] == "failed" and result["error"] == expected, result
    after = wire.status()["boards"][0]
    assert after["lastSuccess"] == before["lastSuccess"] and after["status"] == "failed"
    assert wire.view()["total"] == 1
    if issue == "429":
        wire.now += 200
        assert refresh(connected).status_code == 409
    assert len(wire.calls) == (3 if issue == "robots" else 4)


def lever(key="a", region="global", **changes):
    host = "jobs.eu.lever.co" if region == "eu" else "jobs.lever.co"
    return dict(
        id=key, hostedUrl=f"https://{host}/lab/{key}", text="Python Backend Internship", **changes
    )


@pytest.mark.parametrize("region", ["global", "eu"])
def test_lever_pages(wire, connected, region):
    wire.configure(source("lever", region=region, page_size=2))

    def pages(request):
        assert request.url.host == ("api.eu.lever.co" if region == "eu" else "api.lever.co")
        assert request.url.params["mode"] == "json" and request.url.params["limit"] == "2"
        page = {"0": "ab", "2": "bc", "4": "d"}[request.url.params["skip"]]
        return httpx.Response(200, json=[lever(k, region) for k in page])

    wire.get = pages
    result = refresh(connected).json()
    assert (result["requests"], result["received"], result["inserted"], result["skipped"]) == (
        3,
        5,
        4,
        1,
    )
    assert result["status"] == "partial" and wire.view()["total"] == 4
    wire.configure(source("lever", region=region, page_size=2, max_requests=1))
    assert wire.run([lever("a", region), lever("b", region)])["coverage"] == "incomplete"
    assert wire.run([lever("a", region)])["coverage"] == "complete"
    assert wire.view()["total"] == 4


def test_closed_reopened_and_stale_overlay(wire, connected):
    wire.configure(source("lever"))
    watch(connected)
    assert wire.run([lever()])["newAlerts"] == 1
    item = wire.view()["roles"][0]
    assert connected.put(
        ROOT + "/bookmark", json=dict(**version(wire.view()), key=item["id"], saved=True)
    ).is_success
    connected.app.state.catalog = [
        dict(
            company="Lab",
            application_url=lever()["hostedUrl"],
            title="Stale Python Internship",
            matching=[],
        )
    ]
    assert wire.run([])["closed"] == 0 and wire.view()["total"] == 1
    assert wire.run([lever(state="closed")])["closed"] == 1
    assert wire.view()["total"] == 0
    assert wire.run([lever(state="archived")])["closed"] == 0
    assert wire.run([lever()])["reopened"] == 1
    assert wire.view()["saved"] == [item["id"]]
    assert len(wire.status()["notifications"]) == 1


def test_ashby_visibility_pay_mixed_and_budget(wire, connected):
    wire.configure(source("ashby", "aa"), source(max_run_seconds=2))

    def ashby(key, **extra):
        return dict(jobUrl="https://jobs.ashbyhq.com/aa/" + key, title="Python Internship", **extra)

    payload = dict(
        jobs=[
            ashby(
                "a", isListed=True, compensation=dict(currencyCode="INR", minValue=10, maxValue=20)
            ),
            ashby("b", isListed=False),
            ashby("c"),
        ]
    )
    result = wire.run(payload, "aa")
    assert result["skipped"] == 2 and result["inserted"] == 1
    assert (
        wire.calls[-1]
        == "https://api.ashbyhq.com/posting-api/job-board/aa?includeCompensation=true"
    )
    assert wire.view()["roles"][0]["compensation"] == "INR 10 to 20"
    assert wire.run(greenhouse())["error"] == "source_time_budget"
    assert [s["status"] for s in wire.status()["boards"]] == ["succeeded", "failed"]
    assert wire.view()["total"] == 1
    assert wire.run(dict(jobs=[ashby("a")]), "aa")["closed"] == 0 and wire.view()["total"] == 0
    assert wire.run(dict(jobs=[ashby("a", isListed=True)]), "aa")["reopened"] == 0
    assert not wire.view()["roles"][0]["compensation"]


def test_freehire_aliases(wire, connected):
    watch(connected)
    wire.configure(source(), source("freehire", "feed"), source("lever", "lab2"))
    wire.run(greenhouse())
    row = dict(
        company="Lab",
        title="Python Backend Internship",
        public_slug="first",
        url=greenhouse()["jobs"][0]["absolute_url"],
    )
    result = wire.run({"data": [row, dict(row, public_slug="second", url=None)]}, "feed")
    assert result["coverage"] == "bounded_search" and result["inserted"] == 2
    assert result["manualReviews"] >= 1 and result["newAlerts"] == 1
    assert wire.view()["total"] == 2 and len(wire.status()["notifications"]) == 2
    assert wire.run({"data": [row]}, "feed")["newAlerts"] == 0
    assert all("/go/" not in url for url in wire.calls)
    with connected.app.state.sessions() as s:
        assert len(s.scalars(select(Job)).all()) == 3


@pytest.mark.parametrize("cancel", [False, True])
def test_competing_workers(wire, connected, cancel):
    watch(connected)
    entered, release = Event(), Event()

    def slow(request):
        entered.set()
        assert release.wait(20)
        return httpx.Response(200, json=greenhouse())

    wire.get = slow
    operation = str(uuid4())
    with (
        TestClient(
            connected.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, cookies=connected.cookies
        ) as other,
        ThreadPoolExecutor() as workers,
    ):
        pending = workers.submit(refresh, connected, "lab", operation)
        try:
            assert entered.wait(10)
            assert refresh(other).status_code == 409
            replay = refresh(other, operation=operation)
            assert replay.json()["status"] == "running" and replay.json()["replayed"]
            assert other.get(ROOT + "/boards").json()["boards"][0]["reason"] == "busy"
            assert other.get(ROOT).json()["total"] == 0
            if cancel:
                assert other.post(
                    ROOT + "/boards/cancel", json={"operation": operation, "source": "lab"}
                ).is_success
        finally:
            release.set()
        assert pending.result().status_code == (409 if cancel else 200)
    assert len(wire.calls) == 2
    assert refresh(connected).status_code == 409
    wire.now += 61
    assert refresh(connected, operation=operation).json()["replayed"] and len(wire.calls) == 2
    assert len(wire.status()["notifications"]) == wire.view()["total"] == int(not cancel)
    assert wire.run(greenhouse())["newAlerts"] == int(cancel)
    assert len(wire.calls) == 4 and len(wire.status()["notifications"]) == 1


def test_interruption_conflict_and_stale_finish(wire, connected):
    from app.workbench.boards import execute
    from fastapi import HTTPException

    body = Request(source="lab", operation=str(uuid4()))
    app = connected.app
    lease, _ = reserve(app, body, source())
    assert lease and not wire.calls
    wire.now += 100
    assert wire.status()["boards"][0]["status"] == "interrupted"
    assert refresh(connected, operation=body.operation).json()["status"] == "interrupted"
    assert wire.run(greenhouse(title="Latest Python Internship"))["inserted"] == 1
    with pytest.raises(HTTPException, match="expired_board_claim"):
        execute(app, body, source(), lease)
    assert wire.view()["roles"][0]["title"] == "Latest Python Internship" and len(wire.calls) == 2
    wire.configure(source(page_size=7))
    assert refresh(connected, operation=body.operation).status_code == 409


def test_registry_permissions_and_request_boundary(connected, wire):
    wire.configure(source(), source("github_tracker", "tracker"), source("ashby", "aistudio"))
    watch(connected)
    body = {"operation": str(uuid4()), "source": "lab"}
    path = ROOT + "/boards/refresh"
    assert connected.post(path, json=body, headers={"Origin": "null"}).status_code == 403
    assert (
        connected.post(path, json={**body, "url": "https://unapproved.invalid/"}).status_code == 422
    )
    for name in ("unknown", "tracker", "aistudio"):
        assert refresh(connected, name).status_code == 403
    wire.access.enabled = False
    assert refresh(connected).status_code == 403
    wire.access.enabled = True
    wire.access.permitted = frozenset()
    assert refresh(connected).status_code == 403
    live = source(mode="live", live_enabled=True)
    connected.app.state.boards = BoardAccess([live], enabled=True, permitted=["lab"])
    assert refresh(connected).status_code == 403
    with pytest.raises(ValueError, match="fixture_transport_required"):
        BoardAccess.recorded([live], wire)
    connected.app.state.boards = None
    assert refresh(connected).status_code == 403 and wire.status()["boards"] == []
    assert not wire.calls


def test_recorded_demo(connected):
    connected.app.state.boards = offline_boards()
    boards = connected.get(ROOT + "/boards").json()["boards"]
    assert {b["provider"] for b in boards} == {"lever", "ashby", "greenhouse"}
    for b in boards:
        result = refresh(connected, b["id"]).json()
        assert result["status"] in {"succeeded", "partial"} and result["inserted"] > 0, result
    assert connected.get(ROOT).json()["total"] > 0
