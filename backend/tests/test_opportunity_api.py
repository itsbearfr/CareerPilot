"""Authenticated read query and real local UI parity; no external transport."""
# ruff: noqa: F811

import socket
import threading
import time
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from app.applications.domain import ApplicationError
from app.dashboard.api import create_dashboard
from app.opportunities.schemas import OpportunityQuery, SavedState
from app.opportunities.service import OpportunityService
from app.repositories.planning import PlanningState, initialize, state
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from sqlalchemy import text
from test_application_postgres import db  # noqa: F401
from test_browser_worker import browser_db  # noqa: F401
from test_opportunity_contracts import FIXTURE, LEGACY, opportunity_fixture  # noqa: F401

TOKEN = "phase1-synthetic-local-" + "x" * 40
ORIGIN = "http://127.0.0.1:8011"


@pytest.mark.integration
def test_query_auth_schema_stale_version_and_read_only_parity(browser_db, opportunity_fixture):  # noqa: F811
    engine = browser_db.kw["bind"]
    initialize(engine)
    with engine.begin() as c:
        c.execute(text("TRUNCATE dashboard_local.planning_state"))
    app = create_dashboard(engine, TOKEN, catalog=opportunity_fixture["catalog"])
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        endpoint = "/api/product/opportunities/query"
        assert client.post(endpoint, json={}).status_code == 401
        assert client.post(endpoint, json={}, headers={"x-campaign-key": TOKEN}).status_code == 401
        assert client.post("/login", json={"token": TOKEN}).status_code == 200
        assert (
            client.post(
                endpoint, json={}, headers={"Origin": "https://external.invalid"}
            ).status_code
            == 403
        )
        assert client.post(endpoint, json={}, headers={"Host": "localhost:8011"}).status_code == 403
        rejected = client.post(endpoint, json={"send": "PRIVATE_SYNTHETIC_SENTINEL"})
        assert rejected.status_code == 422 and "PRIVATE_SYNTHETIC_SENTINEL" not in rejected.text
        for invalid_size in (None, 0, 201):
            assert client.post(endpoint, json={"page_size": invalid_size}).status_code == 422
        initial = client.get("/api/product").json()
        assert initial["jobs"] == LEGACY["product"]
        with browser_db.begin() as s:
            row = state(s)
            row.data = {**row.data, **opportunity_fixture["state"]}
            row.version += 1
        with browser_db() as s:
            row = s.get(PlanningState, "operator")
            before, version = deepcopy(row.data), row.version
        assert client.post(endpoint, json={"expected_version": version - 1}).status_code == 409
        for case in LEGACY["queries"]:
            response = client.post(
                endpoint, json={**case["query"], "page_size": 200, "expected_version": version}
            )
            assert response.status_code == 200, response.text
            assert [j["external_id"] for j in response.json()["items"]] == case["external_ids"]
        with browser_db() as s:
            row = s.get(PlanningState, "operator")
            assert row.version == version and row.data == before
        assert client.get("/api/product").json()["jobs"] == initial["jobs"]


@pytest.mark.parametrize("track", ["summer_2027", "six_month_remote"])
def test_actual_campaign_host_uses_exact_shared_rows_and_keeps_route_guards(
    monkeypatch,
    opportunity_fixture,
    track,  # noqa: F811
):
    from app.campaigns import product_host

    monkeypatch.setattr(
        product_host,
        "authority",
        lambda *args: (SimpleNamespace(answer_hashes={}, mode="sandbox"), "synthetic-fence"),
    )
    sessions = SimpleNamespace(begin=lambda: nullcontext(None))

    def forbidden(*args, **kwargs):
        raise AssertionError("Read parity must not prepare or execute")

    host = product_host.services(
        SimpleNamespace(state=SimpleNamespace(catalog=opportunity_fixture["catalog"])),
        sessions,
        "synthetic-budget",
        approved_facts={},
        assets={},
        adapters={},
        asset_loader=forbidden,
        outreach=forbidden,
        monitor=forbidden,
        track=track,
    )
    rows = host.discover()
    assert rows == LEGACY["campaign"][track]
    for external in ["route-hold", "route-manual"]:
        with pytest.raises(ApplicationError, match="portal_requires_intervention"):
            host.evaluate(next(r for r in rows if r["external_id"] == external))
    first = host.evaluate(rows[0])
    assert first["eligibility"] == ("eligible" if track == "summer_2027" else "ineligible")
    assert first["submission_authorized"] is False


@pytest.mark.integration
@pytest.mark.browser
@pytest.mark.parametrize("workspace,width", [(False, 1440), (True, 390)])
def test_actual_discover_views_query_save_hide_restore_and_preserve_context(
    browser_db,
    opportunity_fixture,
    tmp_path,
    workspace,
    width,  # noqa: F811
):
    engine = browser_db.kw["bind"]
    initialize(engine)
    with engine.begin() as c:
        c.execute(text("TRUNCATE dashboard_local.planning_state"))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    app = create_dashboard(
        engine,
        TOKEN,
        port=port,
        catalog=opportunity_fixture["catalog"],
        assistant_config={"storage_root": tmp_path} if workspace else None,
    )
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    errors, external, query_statuses = [], [], []
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": width, "height": 1000}, service_workers="block"
            )

            def boundary(route):
                if route.request.url.startswith(origin + "/"):
                    if workspace and not query_statuses and route.request.url.endswith(
                        "/opportunities/query"
                    ):
                        # Navigate while the initial response is still pending.
                        page.locator('[data-view="discover"]').first.click()
                    route.continue_()
                else:
                    external.append("nonlocal")
                    route.abort()

            context.route("**/*", boundary)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "response",
                lambda response: query_statuses.append(response.status)
                if response.url.endswith("/opportunities/query")
                else None,
            )
            page.goto(origin + "/#" + TOKEN)
            page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
            if workspace:
                assert page.locator("#job-search").is_visible()
            else:
                page.locator('[data-view="discover"]').first.click()
            field = "#job-search" if workspace else "#company-filter"
            with page.expect_response(
                lambda r: r.url.endswith("/opportunities/query") and r.status == 200
            ) as query_response:
                page.locator(field).fill("Tie Labs")
            assert query_response.value.status == 200, query_response.value.text()
            page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
            assert page.locator("#discover-list > *").count() == 2
            with page.expect_response(
                lambda r: r.url.endswith("/product/actions") and r.status == 200
            ), page.expect_response(
                lambda r: r.url.endswith("/opportunities/query") and r.status == 200
            ):
                page.locator("#discover-list > *").first.get_by_role(
                    "button", name="Save", exact=not workspace
                ).first.click()
            page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
            if workspace:
                first = page.locator("#discover-list > *").first
                first.get_by_text("Role details", exact=True).click()
                with page.expect_response(
                    lambda r: r.url.endswith("/product/actions") and r.status == 200
                ), page.expect_response(
                    lambda r: r.url.endswith("/opportunities/query") and r.status == 200
                ):
                    first.get_by_role("button", name="Hide opportunity").click()
                page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
                page.get_by_text("More filters", exact=True).click()
                with page.expect_response(
                    lambda r: r.url.endswith("/opportunities/query") and r.status == 200
                ):
                    page.locator("#hidden-filter").select_option("only")
                page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
                first = page.locator("#discover-list > *").first
                first.get_by_text("Role details", exact=True).click()
                with page.expect_response(
                    lambda r: r.url.endswith("/product/actions") and r.status == 200
                ), page.expect_response(
                    lambda r: r.url.endswith("/opportunities/query") and r.status == 200
                ):
                    first.get_by_role("button", name="Restore opportunity").click()
                page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
                assert "No matches" in page.locator("#discover-list").inner_text()
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
            output = Path("private/phase1")
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / f"phase1-{width}.png"), full_page=True)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
    assert not errors and not external
    assert query_statuses and all(status == 200 for status in query_statuses)


def test_conversation_ordinals_keep_the_recorded_snapshot_after_refresh(opportunity_fixture):  # noqa: F811
    from app.assistant.conversation import resolve
    from app.opportunities.service import chat_opportunities

    catalog = opportunity_fixture["catalog"]
    answer = {
        "opportunities": chat_opportunities(
            catalog, "Python", datetime.fromisoformat(FIXTURE["now"])
        )
    }
    selected = answer["opportunities"][1]["application_url"]
    assert resolve(
        "Explain the second role", None, list(reversed(catalog)), {}, [{"answer": answer}]
    ) == (selected, None)
    service = OpportunityService(lambda: catalog)
    assert service.query(OpportunityQuery(view="campaign"), SavedState()).items
