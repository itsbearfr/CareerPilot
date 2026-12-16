# ruff: noqa: F811
from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from app.browser.general import NetworkBoundary
from app.campaigns.cycle import tick
from app.campaigns.product_host import services
from app.models import Application, ApplicationHistory
from sqlalchemy import select
from test_browser_worker import browser_db, db  # noqa: F401
from test_campaign_authorization import objects
from test_campaign_execution import ADAPTER, DOCUMENT, asset_loader, setup


@pytest.mark.integration
@pytest.mark.browser
def test_existing_catalog_to_canonical_campaign_execution(browser_db):
    budget, _, scope, _ = setup(browser_db)
    catalog = [
        {
            "company": "Synthetic Employer",
            "title": scope.role,
            "location": "India",
            "application_url": scope.url,
            "source": "greenhouse",
            "resume_family": "sde",
            "matching": [{"track": "summer_2027", "alignment_score": 85, "categories": {}}],
        }
    ]
    app = SimpleNamespace(state=SimpleNamespace(catalog=catalog))
    host = services(
        app,
        browser_db,
        budget,
        approved_facts=scope.answers,
        assets={"sde": {"family": "sde", "sha256": scope.resume_sha256}},
        adapters={"greenhouse": ADAPTER},
        asset_loader=asset_loader,
        outreach=lambda: {"status": "blocked_unknown_capacity"},
        monitor=lambda: {"read": 0},
        local_documents={scope.url: DOCUMENT},
    )
    discovered = host.discover()
    assert discovered[0]["evidence_sha256"]
    assert host.evaluate(discovered[0])["score"] == 85
    result = tick(browser_db, budget, host)
    assert len(result["results"]) == 1, result
    assert result["results"][0]["result"]["kind"] == "confirmed"
    with browser_db() as s:
        application = s.scalar(select(Application))
        assert application.package["execution_route"] == "campaign"
        assert application.status == "submitted"
        events = s.scalars(
            select(ApplicationHistory).where(ApplicationHistory.event_id.like("campaign-prepare:%"))
        ).all()
        assert events and all(e.actor == "careerpilot" for e in events)


def test_network_policy_methods_destination_budget_and_pacing():
    manifest, _ = objects(datetime.now(UTC))
    clock = [0.0]
    sleeps = []

    def sleep(seconds):
        clock[0] += seconds
        sleeps.append(seconds)

    boundary = NetworkBoundary(
        manifest.destinations,
        guard=nullcontext,
        max_requests=2,
        monotonic=lambda: clock[0],
        sleep=sleep,
    )

    class Route:
        def __init__(self, method="GET", url="https://careers.example.invalid/jobs/1"):
            self.request = SimpleNamespace(method=method, url=url)
            self.result = None

        def abort(self, reason):
            self.result = "blocked"

        def continue_(self):
            self.result = "permitted"

    for method, url in [
        ("POST", "https://careers.example.invalid/jobs/1"),
        ("GET", "https://unapproved.invalid/jobs/1"),
        ("DELETE", "https://careers.example.invalid/jobs/1"),
    ]:
        route = Route(method, url)
        boundary.route(route)
        assert route.result == "blocked"
    first = Route()
    boundary.route(first)
    assert first.result == "permitted"
    boundary.effects_enabled = True
    second = Route("POST")
    boundary.route(second)
    assert second.result == "permitted" and boundary.effect_requests == 1
    third = Route()
    boundary.route(third)
    assert third.result == "blocked" and boundary.requests == 2 and sleeps == [3]


@pytest.mark.integration
def test_trigger_credential_is_narrow_and_cannot_grant_campaign_authority(browser_db):
    from app.campaigns.cycle import Services
    from app.campaigns.store import activate_local, revoke
    from app.dashboard.api import create_dashboard
    from fastapi.testclient import TestClient

    def host(app, sessions):
        return Services(
            lambda: [], lambda _: None, lambda *a: None, lambda _: None, lambda: [], lambda: {}
        )

    secret = "synthetic-machine-" + "x" * 40
    origin = "http://127.0.0.1:8011"
    app = create_dashboard(
        browser_db.kw["bind"],
        "synthetic-operator-" + "z" * 40,
        campaign_factory=host,
        campaign_trigger_key=secret,
    )
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as c:
        assert c.post("/api/workflows/autonomous-cycle").status_code == 401
        machine = {"x-campaign-key": secret}
        assert c.get("/api/product", headers=machine).status_code == 401
        assert c.post("/api/workflows/autonomous-cycle", headers=machine).status_code == 409
        manifest, _ = objects()
        manifest.actions = ["discover", "report"]
        with browser_db.begin() as s:
            activate_local(s, "sandbox-mvp", manifest, manifest.fingerprint())
        r = c.post("/api/workflows/autonomous-cycle", headers=machine)
        assert r.status_code == 200 and r.json()["external_actions"] is False
        with browser_db.begin() as s:
            revoke(s, "sandbox-mvp", 1)
        assert c.post("/api/workflows/autonomous-cycle", headers=machine).status_code == 409


def test_n8n_export_is_inactive_and_emergency_cli_defaults_to_no_connection():
    import json
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    workflow = json.loads((root / "workflows/n8n/campaign.json").read_text("utf-8"))
    assert workflow["active"] is False and workflow["settings"]["timezone"] == "Asia/Kolkata"
    result = subprocess.run(
        [sys.executable, "scripts/campaign_control.py", "stop"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == {"action": "stop", "dry_run": True, "connections": 0}
