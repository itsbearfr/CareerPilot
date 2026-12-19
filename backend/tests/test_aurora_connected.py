"""Local workspace projections using only disposable records."""
# ruff: noqa: F401,F811

from datetime import UTC, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from app.dashboard import aurora
from app.dashboard.api import create_dashboard
from app.dashboard.aurora_data import activity, calendar
from app.repositories.planning import PlanningState, state
from fastapi.testclient import TestClient
from test_application_postgres import db
from test_browser_worker import browser_db
from test_candidate_profiles import JOB, ORIGIN, TOKEN, profiles

ROOT = "/api/v2/aurora"
NOW = datetime.fromisoformat("2026-03-08T05:05:00+00:00")


def event(i, at, kind="interview"):
    return {"id": str(i), "at": at, "kind": kind, "title": "Scheduled event"}


def test_local_day_boundaries_and_distinct_action_scopes():
    rows = [
        event(1, "2026-03-08T04:59:00Z"),
        event(2, "2026-03-08T05:00:00Z"),
        event(2, "2026-03-08T05:00:00Z"),
        event(3, "2026-03-09T03:59:00Z", "deadline"),
        event(4, "2026-03-09T04:00:00Z", "deadline"),
        event(5, "2026-03-08T16:00:00Z", "assessment"),
    ]
    data = {
        "deadlines": rows,
        "writing": [
            dict(
                id=str(i),
                title="Draft",
                company="Lab",
                requires_review=review,
                external_action=sent,
            )
            for i, (review, sent) in enumerate([(True, False), (False, False), (True, True)])
        ],
        "packages": [
            dict(
                kind="real_opportunity_local_preparation",
                job_key="a",
                track="t",
                stage="awaiting_confirmation",
                package_hash="v1",
                title="Draft",
                company="Lab",
            )
        ],
    }
    apps = [
        SimpleNamespace(
            id=str(i),
            job_key="a",
            campaign_ref="t",
            title="Role",
            company="Lab",
            updated_at=NOW,
            status=status,
            next_action="review",
            package_hash="v1",
            approved_hash=approved,
            blockers=[],
        )
        for i, (status, approved) in enumerate(
            [
                ("prepared", None),
                ("prepared", "v1"),
                ("needs_verification", None),
                ("interview", None),
            ]
        )
    ]
    result = activity(data, apps, NOW, ZoneInfo("America/New_York"))
    assert result["counts"] == dict(
        interviews=1, deadlines=1, assessments=1, scheduled=3, approvals=1, drafts=1, outstanding=3
    )
    assert {a["kind"] for a in result["actions"]} == {"approval", "draft", "reconciliation"}
    assert len(result["events"]) == 4 and not result["events"][-1]["today"]
    assert len(result["applications"]) == 4
    assert len(calendar(rows, NOW, ZoneInfo("Asia/Kolkata"))) == 5
    with pytest.raises(ValueError):
        calendar([event(1, "2026-03-08T15:00:00")], NOW, ZoneInfo("UTC"))


def test_connected_requires_explicit_local_profile_host():
    with pytest.raises(ValueError, match="connected_aurora"):
        create_dashboard(None, TOKEN, aurora_connected=True)
    for opts in (dict(production_review=True), dict(campaign_factory=object())):
        with pytest.raises(ValueError, match="local_simulation"):
            create_dashboard(
                None,
                TOKEN,
                profiles_enabled=True,
                aurora_enabled=True,
                aurora_connected=True,
                **opts,
            )


@pytest.fixture
def connected(profiles, tmp_path, monkeypatch):
    monkeypatch.setattr(aurora, "BUILD", tmp_path)
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<html data-aurora="demo"></html>')
    catalog = [
        dict(JOB, application_url=f"https://local.invalid/{i}", company=f"Lab {i}")
        for i in range(11)
    ]
    catalog.append(dict(JOB, company="Hidden example", is_fixture=True))
    app = create_dashboard(
        profiles.sessions.kw["bind"],
        TOKEN,
        profiles_enabled=True,
        aurora_enabled=True,
        aurora_connected=True,
        catalog=catalog,
    )
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as http:
        assert http.get(ROOT).status_code == 401
        assert http.post("/login", json={"token": TOKEN}).status_code == 200
        yield http


@pytest.mark.integration
def test_local_profile_truth_and_read_isolation(connected, profiles):
    http = connected
    assert 'data-aurora="connected"' in http.get("/v2/").text
    response = http.get(ROOT)
    assert response.headers["cache-control"] == "no-store"
    first = response.json()
    assert first["name"] is None and first["timezone"] == "UTC" and first["saved"] == []
    assert first["roles"][0]["match"] is None and first["counts"]["outstanding"] == 0
    assert first["total"] == 11 and len(first["roles"]) == 3
    with profiles.sessions() as s:
        assert s.get(PlanningState, "operator") is None
    path = "/api/v2/profile"
    view = http.post(path, json={"timezone": "Asia/Kolkata"}).json()
    edit = http.put(
        path,
        json={
            "expected_version": view["version"],
            "claims": [
                {"kind": "full_name", "value": "Sky Example"},
                {"kind": "skill", "value": "Python"},
            ],
        },
    ).json()
    assert http.get(ROOT).json()["name"] is None
    changed = http.post(
        path + "/review",
        json={
            "expected_version": edit["version"],
            "decisions": [{"id": f["id"], "action": "confirm"} for f in edit["facts"]],
        },
    ).json()
    with profiles.sessions.begin() as s:
        row = state(s)
        row.data = {
            **row.data,
            "deadlines": [event(1, datetime.now(UTC).isoformat())],
            "writing": [
                dict(
                    id="1",
                    title="Draft",
                    company="Lab",
                    text="UNEXPOSED",
                    requires_review=True,
                    external_action=False,
                )
            ],
        }
    result = http.get(ROOT)
    body = result.json()
    assert body["name"] == "Sky Example" and body["profileVersion"] == changed["version"]
    assert body["timezone"] == "Asia/Kolkata" and body["roles"][0]["skills"] == ["Python"]
    assert body["counts"]["interviews"] == body["counts"]["drafts"] == 1
    assert "UNEXPOSED" not in result.text and "application_url" not in result.text
    assert (
        http.post(ROOT + "/search", json={"version": 1, "profileVersion": None}).status_code == 409
    )


@pytest.mark.integration
def test_shared_saved_keys_paging_and_conflicts(connected):
    http = connected
    versions = {"version": 1, "profileVersion": None}
    url = ROOT + "/search"
    page = http.post(url, json={**versions, "page": 2, "mode": "remote"}).json()
    assert page["page"] == 2 and len(page["items"]) == 3
    assert http.post(url, json={**versions, "text": "Lab 3"}).json()["total"] == 1
    key = page["items"][0]["id"]
    path = ROOT + "/bookmark"
    change = {**versions, "key": key, "saved": True}
    assert http.put(path, json=change, headers={"Origin": "null"}).status_code == 403
    assert http.put(path, json={**change, "action": "approve"}).status_code == 422
    assert http.put(path, json={**change, "key": "f" * 64}).status_code == 409
    assert http.put(path, json=change).json() == {"version": 2, "key": key, "saved": True}
    assert http.put(path, json=change).status_code == 409
    assert http.get("/api/product").json()["saved"] == [key]
    assert http.get(ROOT).json()["saved"] == [key]
    assert http.post(url, json={**versions, "version": 2, "scope": "saved"}).json()["total"] == 1
    assert http.put(path, json={**change, "version": 2, "saved": False}).json()["version"] == 3
    assert http.get(ROOT).json()["saved"] == []
    actual = http.get("/api/product").json()
    assert actual["planning_stopped"] is True and not actual["saved"]
    assert [e["action"] for e in actual["events"]] == ["save", "unsave"]


@pytest.mark.integration
def test_demo_profile_never_supplies_connected_identity(connected):
    assert connected.post("/api/v2/profile", json={"mode": "demo"}).status_code == 200
    result = connected.get(ROOT).json()
    assert result["profileVersion"] is None and result["name"] is None
