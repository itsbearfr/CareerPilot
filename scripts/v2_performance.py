"""Synthetic Phase 0 measurements, invoked through the guarded v2_baseline runner."""

import io
import json
import math
import os
import platform
import socket
import statistics
import threading
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from importlib.metadata import version

from v2_baseline import OUTPUT, ROOT, disposable_engine


def run():
    import httpx
    import uvicorn
    from app.adapters.base import FetchResult
    from app.applications.fixtures import scenario
    from app.assistant.documents import extract_bounded
    from app.assistant.intents import opportunity_answer
    from app.core.config import Settings, SourceConfig
    from app.dashboard.api import create_dashboard
    from app.dashboard.product import jobs
    from app.main import create_app
    from app.matching.engine import match
    from app.matching.schemas import MatchRequest
    from app.models import Base
    from app.schemas import NormalizedJob
    from app.services.discovery import discover
    from docx import Document
    from fastapi.testclient import TestClient
    from playwright.sync_api import sync_playwright
    from sqlalchemy import event, text
    from sqlalchemy.orm import sessionmaker

    engine = disposable_engine()
    sessions = sessionmaker(engine)
    fixture = json.loads((ROOT / "backend/tests/fixtures/v2_baseline.json").read_text("utf-8"))
    now = datetime.fromisoformat(fixture["now"])
    # Only synthetic test data, after the endpoint/owner/purpose guard above.
    with engine.begin() as connection:
        tables = ", ".join('public."' + t.name + '"' for t in Base.metadata.sorted_tables)
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        connection.execute(text("TRUNCATE dashboard_local.planning_state"))
    catalog = []
    normalized = []
    for i in range(500):
        row = deepcopy(fixture["catalog"][0])
        row.update(company=f"Synthetic Lab {i:04d}", external_id=str(i))
        row["application_url"] = f"https://baseline.invalid/jobs/{i}"
        catalog.append(row)
        normalized.append(NormalizedJob.model_validate({**row, "discovered_at": now}))
    settings = Settings(
        _env_file=None, database_url=os.environ["TEST_DATABASE_URL"],
        discovery_api_key="phase0-synthetic-key-" + "x" * 40,
    )
    source = SourceConfig(id="phase0", adapter="greenhouse", board="baseline", company="Synthetic")

    class Adapter:
        def fetch(self, source):
            return FetchResult(jobs=normalized, received=len(normalized), skipped=0)

    queries = [0]

    def query(*args):
        queries[0] += 1

    event.listen(engine, "before_cursor_execute", query)
    measurements = {}

    def measure(name, fn, count=30, warmups=3):
        for _ in range(warmups):
            fn()
        samples, counts = [], []
        for _ in range(count):
            before = queries[0]
            started = time.perf_counter()
            fn()
            samples.append((time.perf_counter() - started) * 1000)
            counts.append(queries[0] - before)
        ordered = sorted(samples)
        measurements[name] = {
            "samples": count, "warmups": warmups,
            "p50_ms": round(statistics.median(samples), 3),
            "p95_ms": round(ordered[math.ceil(count * .95) - 1], 3),
            "sql_statements_min": min(counts), "sql_statements_max": max(counts),
        }

    measure("discovery_insert_500", lambda: discover(source, Adapter(), sessions, settings), 1, 0)
    measure("discovery_update_500", lambda: discover(source, Adapter(), sessions, settings), 5, 1)
    measure("product_projection_500", lambda: jobs(catalog))
    measure("chat_search_500", lambda: opportunity_answer(catalog, fixture["query"], now=now))
    _, preparation = scenario(now)
    request = MatchRequest(
        candidate=preparation.bundle["candidate"], campaign=preparation.bundle["campaign"],
        job=preparation.job, duplicate_known=False, as_of=now.date(),
    )
    measure("matching_one_reviewed_role", lambda: match(request), 100, 10)
    document = Document()
    for line in ["Synthetic Student", "Education", "BTech 2028", "Skills", "Python, SQL",
                 "Projects", "Built a synthetic search prototype with 12 documents."]:
        document.add_paragraph(line)
    content = io.BytesIO()
    document.save(content)
    raw = content.getvalue()
    measure("docx_extraction_child_process", lambda: extract_bounded(raw, "synthetic.docx"), 10, 1)
    headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
    with TestClient(create_app(settings, engine=engine)) as client:
        def get_jobs():
            response = client.get("/jobs?limit=200", headers=headers)
            assert response.status_code == 200 and len(response.json()) == 200

        measure("api_jobs_200_inprocess", get_jobs)
    token = "phase0-synthetic-browser-" + "x" * 40
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    app = create_dashboard(
        engine, token, port=port, catalog=catalog, public_discovery_enabled=False,
        assistant_config={"storage_root": OUTPUT / "documents"},
    )
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        assert client.post("/login", json={"token": token}).status_code == 200

        def product():
            assert client.get("/api/product").status_code == 200

        def chat():
            response = client.post("/api/product/assistant/chat", json={"question": "hello"})
            assert response.status_code == 200

        measure("dashboard_api_500_inprocess", product)
        measure("chat_help_disabled_provider", chat)
    tracemalloc.start()
    jobs(catalog)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, access_log=False, log_level="error"
    ))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    browser_errors, external = [], []
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(.05)
        assert server.started
        with httpx.Client(base_url=origin, trust_env=False, headers={"Origin": origin}) as client:
            assert client.post("/login", json={"token": token}).status_code == 200

            def concurrent():
                with ThreadPoolExecutor(max_workers=8) as pool:
                    responses = list(pool.map(lambda _: client.get("/api/product"), range(16)))
                assert all(r.status_code == 200 for r in responses)

            measure("loopback_16_product_requests_8_workers", concurrent, 5, 1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(service_workers="block")

            def boundary(route):
                if route.request.url.startswith(origin + "/"):
                    route.continue_()
                else:
                    external.append("blocked_nonlocal_request")
                    route.abort()

            context.route("**/*", boundary)
            page = context.new_page()
            page.on("pageerror", lambda error: browser_errors.append(type(error).__name__))
            overflow = {}
            for width, height in [(1440, 1000), (390, 844)]:
                page.set_viewport_size({"width": width, "height": height})

                def load():
                    before = queries[0]
                    # Fragment-only navigation can reuse the document and report no SQL.
                    page.goto("about:blank")
                    with page.expect_response(
                        lambda r: r.url.endswith("/api/product/assistant/alerts")
                        and r.status == 200
                    ) as loaded:
                        page.goto(origin + "/#" + token)
                    loaded.value.finished()
                    page.locator("#workspace").wait_for(state="visible")
                    page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
                    page.locator('[data-view="discover"]').click()
                    with page.expect_response(
                        lambda r: r.url.endswith("/api/product/opportunities/query")
                        and r.status == 200
                    ):
                        page.locator("#job-search").fill("Python")
                    page.locator("#discover-list[aria-busy=false]").wait_for(state="attached")
                    assert page.locator("#result-count").inner_text() == "500 opportunities"
                    assert page.locator("#discover-list > *").count() == 8
                    assert queries[0] - before >= 11

                measure(f"workspace_load_and_search_{width}px", load, 5, 1)
                overflow[str(width)] = page.evaluate(
                    "document.documentElement.scrollWidth > innerWidth"
                )
                page.screenshot(path=str(OUTPUT / f"workspace-{width}.png"), full_page=True)
            browser_version = browser.version
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
        engine.dispose()
    report = {
        "synthetic": True, "fixture_clock": fixture["now"], "catalog_rows": 500,
        "docx_bytes": len(raw), "python": platform.python_version(),
        "os": platform.platform(), "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
        "versions": {name: version(name) for name in ["fastapi", "sqlalchemy", "playwright"]},
        "browser": browser_version, "measurements": measurements,
        "projection_peak_python_allocated_bytes": peak,
        "browser_errors": browser_errors, "external_browser_requests": len(external),
        "horizontal_overflow": overflow, "real_provider_calls": 0,
        "limits": [
            "Local synthetic measurements; no production throughput or model-quality claim.",
            "API timings include TestClient overhead; browser timings use loopback HTTP.",
            "Document ZIP timestamps vary; extracted synthetic text and fixture clock are fixed.",
            "tracemalloc measures Python allocations, not process RSS or Chromium memory.",
            "Small-sample p95 values are descriptive maxima, not stable estimates.",
        ],
    }
    (OUTPUT / "performance.json").write_text(json.dumps(report, indent=2), "utf-8")
    print(json.dumps(report, indent=2))
    assert not browser_errors and not external
