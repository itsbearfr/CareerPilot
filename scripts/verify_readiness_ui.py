"""Offline UI verification with retained public catalog and private package metadata.

All browser requests are fulfilled in memory. No running service, credential or DB needed.
"""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "backend/app/dashboard/static"


def main():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    catalog = json.loads((ROOT / "private/discovery_pilot_v1/catalog.json").read_text("utf-8"))
    folder = ROOT / "private/discovery_pilot_v1/review_packages"
    reviews = []
    for entry in json.loads((folder / "manifest.json").read_text("utf-8")).values():
        path = (folder / entry["file"]).resolve()
        assert path.parent == folder.resolve()
        data = json.loads(path.read_text("utf-8"))
        reviews.append(
            {
                "company": entry["company"],
                "title": entry["title"],
                "url": entry["url"],
                "package": {
                    k: data.get(k)
                    for k in ("resume", "package_hash", "version", "campaign_ref", "blockers")
                },
            }
        )
    api = {
        "/api/catalog": {"jobs": catalog},
        "/api/review-packages": {"packages": reviews},
        "/api/overview": {
            "applications": [],
            "open_production_blockers": [],
            "outreach": [],
            "responses": [],
            "notifications": [],
            "outbox": [],
            "revision": "offline-fixture",
            "browser_revision": "offline-fixture",
            "database": "no_database_access",
        },
        "/api/worker": {"stopped": True, "jobs": []},
        "/api/integration-sandbox/budgets/sandbox-mvp": {
            "config": {"eligibility": 200, "preparation": 50, "submission": 30, "outreach": 10},
            "used": {},
            "local_day": "offline",
        },
    }
    report = {
        "mode": "offline_route_fulfilled_ui",
        "new_external_requests": 0,
        "mutations": 0,
        "errors": [],
        "checks": [],
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1100}, service_workers="block"
        )

        def route(request):
            u = urlsplit(request.request.url)
            assert u.netloc == "127.0.0.1:8011"
            assert request.request.method == "GET"
            if u.path in api:
                request.fulfill(json=api[u.path])
            else:
                filename = "index.html" if u.path == "/" else u.path.removeprefix("/static/")
                assert filename in {"index.html", "style.css", "app.js", "readiness.js"}
                mime = (
                    "text/html"
                    if filename.endswith("html")
                    else "text/css"
                    if filename.endswith("css")
                    else "application/javascript"
                )
                request.fulfill(
                    body=(STATIC / filename).read_text("utf-8"),
                    content_type=mime + "; charset=utf-8",
                )

        context.route("**/*", route)
        page = context.new_page()
        page.on("pageerror", lambda e: report["errors"].append(type(e).__name__))
        page.goto("http://127.0.0.1:8011/")
        page.locator("#workspace").wait_for(state="visible")
        page.locator('[data-page="readiness"]').click()
        page.get_by_text("First real application", exact=True).wait_for()
        assert page.locator("#ready-job option:checked").inner_text().startswith("Ethereal")
        assert "Uncertain" in page.locator("#ready-summary").inner_text()
        assert "Verified AI" in page.locator("#ready-package").inner_text()
        assert "Not granted" in page.locator("#ready-gates").inner_text()
        assert "Unknown" in page.locator("#ready-gates").inner_text()
        report["checks"].append(
            "Ethereal prioritized; AI asset recognized; no submission permission"
        )
        page.locator("#ready-track").select_option("six_month_remote")
        assert "Ineligible under current terms" in page.locator("#ready-summary").inner_text()
        assert "six month campaign requires remote" in page.locator("#ready-conflicts").inner_text()
        report["checks"].append(
            "campaign-specific onsite conflict remains separate from missing evidence"
        )
        page.locator("#ready-track").select_option("summer_2027")
        page.screenshot(path=str(ROOT / "docs/milestone2_readiness_dashboard.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        report["checks"].append("mobile layout has no horizontal overflow")
        context.close()
        browser.close()
    assert not report["errors"]
    (ROOT / "docs/milestone2_ui_verification.json").write_text(
        json.dumps(report, indent=2), "utf-8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
