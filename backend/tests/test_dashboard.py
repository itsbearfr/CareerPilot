from uuid import uuid4

import pytest
from app.dashboard.api import create_dashboard
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from test_application_postgres import db  # noqa: F401
from test_browser_worker import browser_db  # noqa: F401

TOKEN = "local-test-access-" + "x" * 40
ORIGIN = "http://127.0.0.1:8011"
pytestmark = [pytest.mark.integration, pytest.mark.browser]


@pytest.fixture
def dashboard(browser_db):  # noqa: F811
    with browser_db.begin() as s:
        s.execute(
            text(
                "TRUNCATE communication_notifications, communication_bindings, "
                "incoming_communications, communication_events, communication_outbox, "
                "outreach, outreach_campaigns, recruiter_contacts"
            )
        )
    app = create_dashboard(browser_db.kw["bind"], TOKEN)
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        yield client


def login(client):
    assert client.post("/login", json={"token": TOKEN}).status_code == 200


def test_dashboard_security_and_no_live_routes(dashboard):
    c = dashboard
    assert c.get("/api/overview").status_code == 401
    assert c.post("/login", json={"token": "wrong"}).status_code == 401
    assert (
        c.post(
            "/login", json={"token": TOKEN}, headers={"Origin": "https://evil.invalid"}
        ).status_code
        == 403
    )
    login(c)
    assert c.get("/api/overview", headers={"Host": "evil.invalid:8011"}).status_code == 403
    assert c.post("/api/send", json={}).status_code == 404
    assert c.post("/api/discovery", json={}).status_code == 404
    assert c.get("/api/overview").json()["production_capacity"] is None
    assert "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]
    assert c.cookies.get("cp_local") != TOKEN
    assert c.get("/api/overview").json()["live_execution_enabled"] is False


def test_dashboard_refuses_deployed_database():
    engine = create_engine("postgresql+psycopg://user:invalid@127.0.0.1/careerpilot")
    with pytest.raises(ValueError, match="isolated_dashboard"):
        create_dashboard(engine, TOKEN)
    engine.dispose()


def test_expired_session_can_reauthenticate_without_service_restart(dashboard, monkeypatch):
    from types import SimpleNamespace

    from app.dashboard import api

    clock = [api.time.monotonic()]
    monkeypatch.setattr(api, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    login(dashboard)
    original = dashboard.cookies.get("cp_local")
    clock[0] += 43201
    assert dashboard.get("/api/overview").status_code == 401
    assert dashboard.post("/login", json={"token": "wrong"}).status_code == 401
    login(dashboard)
    assert dashboard.cookies.get("cp_local") != original
    assert dashboard.get("/api/overview").status_code == 200
    assert (
        dashboard.get("/api/overview", headers={"Cookie": "cp_local=" + original}).status_code
        == 401
    )
    clock[0] += 43201
    assert dashboard.get("/api/overview").status_code == 401


def test_dashboard_full_lifecycle_all_three_portals(dashboard):
    c = dashboard
    login(c)
    for portal in ("greenhouse", "lever", "ashby"):
        body = {"operation_id": uuid4().hex, "portal": portal, "family": "ai"}
        prepared = c.post("/api/prepare", json=body)
        assert prepared.status_code == 200, prepared.text
        a = prepared.json()
        assert a["status"] == "prepared", a
        assert c.post("/api/prepare", json=body).json()["application_id"] == a["application_id"]
        preview = c.get(f"/api/preview/{a['application_id']}/{portal}").json()
        payload = {
            "expected_version": a["version"],
            "package_hash": a["package_hash"],
            "preview_hash": preview["preview_sha256"],
            "portal": portal,
            "action": "local_mock_submit",
        }
        endpoint = "/api/approve/" + a["application_id"]
        bad = c.post(endpoint, json={**payload, "package_hash": "f" * 64})
        assert bad.status_code == 409
        queued = c.post(endpoint, json=payload)
        assert queued.status_code == 200, queued.text
        assert c.post(endpoint, json=payload).json()["replayed"]
        result = c.post("/api/worker/run", json={})
        assert result.status_code == 200, result.text
        assert result.json()["result"]["kind"] == "confirmed", result.text
        assert result.json()["result"]["simulated"] is True
        assert c.post("/api/worker/run", json={}).json()["result"] is None
        assert c.post(endpoint, json=payload).json()["replayed"]
        assert (
            c.get("/api/sandbox/applications/" + a["application_id"]).json()["status"]
            == "submitted"
        )
    used = c.get("/api/integration-sandbox/budgets/sandbox-mvp").json()["used"]
    assert used["submission"] == 3


def test_dashboard_stop_and_limits(dashboard):
    c = dashboard
    login(c)
    state = c.get("/api/worker").json()
    payload = {"stopped": True, "expected_generation": state["generation"]}
    assert c.post("/api/worker/stop", json=payload).status_code == 200
    assert c.get("/api/worker").json()["stopped"]
    assert c.post("/api/worker/run", json={}).status_code == 409
    budget = c.get("/api/integration-sandbox/budgets/sandbox-mvp").json()
    body = {"expected_version": budget["version"], "limits": {**budget["config"], "submission": 1}}
    assert c.put("/api/integration-sandbox/budgets/sandbox-mvp", json=body).status_code == 200
    assert c.put("/api/integration-sandbox/budgets/sandbox-mvp", json=body).status_code == 409
    assert c.get("/api/overview").json()["production_capacity"] is None


def test_dashboard_mock_communications_deduplicate(dashboard):
    c = dashboard
    login(c)
    draft = c.post("/api/communications/sandbox/outreach", json={})
    assert draft.status_code == 200, draft.text
    path = "/api/communications/sandbox/dispatch/" + draft.json()["outbox_id"]
    assert c.post(path, json={}).status_code == 200
    assert c.post(path, json={}).status_code == 200
    first = c.post("/api/communications/sandbox/monitor", json={})
    assert first.status_code == 200, first.text
    assert first.json()["messages_created"] == 1
    assert c.post("/api/communications/sandbox/monitor", json={}).json()["messages_created"] == 0
    assert c.get("/api/overview").json()["notifications"]


def test_dashboard_catalog_read_only_and_external_text_is_not_html(dashboard):
    c = dashboard
    login(c)
    assert c.get("/api/catalog").json()["submission_authorized"] is False
    assert c.post("/api/catalog", json={"url": "https://employer.invalid"}).status_code == 405
    js = c.get("/static/app.js").text
    assert "innerHTML" not in js
    assert "textContent" in js
