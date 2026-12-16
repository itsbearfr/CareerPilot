"""Desktop/mobile local UI roundtrip; temporary loopback server, fictional data only."""

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from app.dashboard.api import create_dashboard
from playwright.sync_api import sync_playwright
from test_independent_executor import browser_db, db, store  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.browser]


def test_independent_dashboard_desktop_mobile(store):  # noqa: F811
    token = "synthetic-ui-" + "x" * 50
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = create_dashboard(store.kw["bind"], token, port=port)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    root = Path(__file__).resolve().parents[2]
    out = root / "private/milestone2_readiness/independent_ui"
    out.mkdir(exist_ok=True)
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(root / "private/phase5/browsers")
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors = []
            external = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            origin = f"http://127.0.0.1:{port}"

            def route(r):
                if r.request.url.startswith(origin + "/"):
                    r.continue_()
                else:
                    external.append(r.request.url)
                    r.abort()

            page.route("**/*", route)
            page.goto(origin + "/?developer=independent#" + token)
            page.locator("#workspace").wait_for(state="visible")
            page.locator("[data-view=applications]").click()
            page.get_by_role(
                "button", name="Prepare synthetic Ethereal application", exact=True
            ).click()
            page.get_by_role("button", name="Review exact local package", exact=True).click()
            page.get_by_label("I agree to the Privacy Policy", exact=False).check()
            page.get_by_label(
                "I am attending and approve exactly one local synthetic submission", exact=False
            ).check()
            page.get_by_role(
                "button", name="Approve one local synthetic attempt", exact=True
            ).click()
            page.get_by_role("button", name="Run approved local attempt", exact=True).click()
            page.get_by_text("Synthetic receipt", exact=True).wait_for(timeout=30000)
            assert page.get_by_text("Real execution is disabled.", exact=False).is_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.locator("#independent-executor").screenshot(path=str(out / "desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.locator("#independent-executor").screenshot(path=str(out / "mobile.png"))
            assert not errors and not external
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "desktop_width": 1440,
                        "mobile_width": 390,
                        "errors": errors,
                        "external_requests": external,
                        "local_synthetic_roundtrip": "passed",
                        "overflow": False,
                    },
                    indent=2,
                )
            )
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
