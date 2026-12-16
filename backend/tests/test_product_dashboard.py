import pytest
from app.dashboard.api import create_dashboard
from app.dashboard.product import initialize
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_application_postgres import db  # noqa: F401
from test_browser_worker import browser_db  # noqa: F401

TOKEN = "local-product-synthetic-" + "z" * 40
ORIGIN = "http://127.0.0.1:8011"
JOB = {
    "company": "Fixture Labs",
    "title": "AI Engineering Intern",
    "score": 80,
    "resume_family": "ai",
    "application_url": "https://fixture.invalid/apply",
    "matching": [
        {
            "track": "summer_2027",
            "alignment_score": 80,
            "categories": {"missing_employer_information": ["stipend_unconfirmed"]},
        }
    ],
}
pytestmark = pytest.mark.integration


@pytest.fixture
def client(browser_db):  # noqa: F811
    engine = browser_db.kw["bind"]
    initialize(engine)
    with engine.begin() as c:
        c.execute(text("TRUNCATE dashboard_local.planning_state"))
    app = create_dashboard(engine, TOKEN, catalog=[JOB], history={"applications": []})
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        assert c.get("/api/product").status_code == 401
        assert c.post("/login", json={"token": TOKEN}).status_code == 200
        yield c


def perform(c, action, payload=None):
    version = c.get("/api/product").json()["version"]
    return c.post(
        "/api/product/actions",
        json={"action": action, "expected_version": version, "payload": payload or {}},
    )


def test_save_dismiss_preparation_idempotency(client):
    c = client
    key = c.get("/api/product").json()["jobs"][0]["key"]
    assert perform(c, "save", {"key": key}).status_code == 200
    assert perform(c, "dismiss", {"key": key}).json()["dismissed"] == [key]
    assert perform(c, "restore", {"key": key}).json()["dismissed"] == []
    for _ in range(2):
        response = perform(c, "prepare", {"key": key, "track": "summer_2027"})
        assert response.status_code == 200, response.text
        assert len(response.json()["packages"]) == 1
    package = response.json()["packages"][0]
    assert not package["submission_authorized"] and "stipend_unconfirmed" not in package["blockers"]


def test_local_planning_stop_and_no_live_actions(client):
    assert perform(client, "plan_cycle").status_code == 409
    assert perform(client, "planning_stop", {"stopped": False}).status_code == 200
    assert perform(client, "plan_cycle").status_code == 200
    state = client.get("/api/product").json()
    assert state["last_run"]["submitted"] == 0 and state["production_outreach_stop"]
    assert perform(client, "send").status_code == 409
    assert perform(client, "submit").status_code == 409
    assert state["production_capacity"] is None


def test_preferences_versioned_without_promoting_candidate_facts(client):
    r = perform(client, "preferences", {"summer_end": "2027-07-31"})
    assert r.status_code == 200
    assert r.json()["preference_versions"][0]["status"] == "proposed_not_verified"
    assert perform(client, "preferences", {"live_authorized": True}).status_code == 409
    assert (
        client.post(
            "/api/product/actions",
            json={"action": "preferences", "expected_version": 1, "payload": {}},
        ).status_code
        == 409
    )


def test_developer_separation_and_real_only_read_model(client):
    assert "/static/product.js" in client.get("/").text
    assert "/static/app.js" in client.get("/developer").text
    p = client.get("/api/product").json()
    assert p["history"]["applications"] == [] and p["packages"] == []
    assert "outbox" not in p and "mock_gmail" not in p


def workflow(c, action, payload):
    return c.post(
        "/api/workflows",
        json={
            "action": action,
            "expected_version": c.get("/api/product").json()["version"],
            "payload": payload,
        },
    )


def test_complete_assisted_ui_api_flow_and_response_deduplication(client):
    key = client.get("/api/product").json()["jobs"][0]["key"]
    assert perform(client, "prepare", {"key": key}).status_code == 200
    assert workflow(client, "assisted_prepare", {"job_key": key}).status_code == 200
    app = client.get("/api/workflows").json()["assisted"][0]
    assert app["owner"] == "careerpilot" and not app["simulated"]
    # These are synthetic API-test inputs, not a real message or actual employer evidence.
    payload = {
        "reference": "synthetic-response-" + app["id"],
        "subject": "Interview invitation",
        "body": "Interview date 2027-06-01T10:00:00+05:30. Do not contact again.",
        "application_id": app["id"],
    }
    assert workflow(client, "review_response", payload).status_code == 200
    assert workflow(client, "review_response", payload).status_code == 200
    rows = client.get("/api/workflows").json()["responses"]
    mine = [r for r in rows if r["application_id"] == app["id"]]
    assert len(mine) == 1 and mine[0]["result"]["contact_hold"]
    assert mine[0]["result"]["analysis"]["category"] == "interview"
    assert client.get("/api/workflows").json()["assisted"][0]["status"] == "prepared"
    assert client.post("/api/product/discover").status_code == 409
    assert (
        workflow(
            client,
            "model_preferences",
            {"provider": "openai", "model": "fixture", "paid_authorized": True},
        ).status_code
        == 409
    )


def test_campaign_stop_and_no_execution_capability(client):
    v = client.get("/api/product").json()["version"]
    assert (
        client.post(
            "/api/workflows/campaign-run",
            json={"action": "run", "expected_version": v, "payload": {}},
        ).status_code
        == 409
    )
    assert perform(client, "planning_stop", {"stopped": False}).status_code == 200
    v = client.get("/api/product").json()["version"]
    r = client.post(
        "/api/workflows/campaign-run", json={"action": "run", "expected_version": v, "payload": {}}
    )
    assert r.status_code == 200 and r.json()["submitted"] == 0 and r.json()["emails_sent"] == 0


def test_production_review_cannot_relabel_disposable_database(browser_db):  # noqa: F811
    with pytest.raises(ValueError, match="isolated_dashboard_database_required"):
        create_dashboard(browser_db.kw["bind"], TOKEN, production_review=True)
