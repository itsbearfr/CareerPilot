"""Exercise only the loopback local MVP UI. No external URL or real candidate form action."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")


def main():
    token = json.loads((ROOT / "private/mvp/access.json").read_text())["token"]
    report = {"scope": "local_ui_synthetic_only", "external_requests": 0, "errors": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000}, service_workers="block"
        )

        def boundary(route):
            u = urlsplit(route.request.url)
            if u.scheme == "http" and u.hostname == "127.0.0.1" and u.port == 8011:
                route.continue_()
            else:
                report["external_requests"] += 1
                route.abort()

        context.route("**/*", boundary)
        page = context.new_page()
        page.on("pageerror", lambda e: report["errors"].append(type(e).__name__))
        page.goto("http://127.0.0.1:8011/#" + token)
        page.locator("#workspace").wait_for(state="visible")
        assert page.url == "http://127.0.0.1:8011/"
        page.locator('[data-page="operations"]').click()
        page.locator("#resume").click()
        page.get_by_text("Local mock worker enabled", exact=True).wait_for()
        page.locator('[data-page="overview"]').click()
        page.locator("#prepare").click()
        page.locator("#review-card").wait_for(state="visible")
        assert len(page.locator("#review-summary code").first.inner_text()) == 64
        page.locator("#action").select_option("local_mock_submit")
        page.locator("#approve").click()
        page.get_by_text("Local job queued.", exact=True).wait_for()
        page.locator('[data-page="operations"]').click()
        page.locator("#run").click()
        page.get_by_text("Synthetic result: confirmed", exact=True).wait_for(timeout=45000)
        report["mock_submission"] = "confirmed_synthetic"
        page.locator("#run").click()
        page.get_by_text("No eligible queued jobs.", exact=True).wait_for()
        report["duplicate_dispatch"] = "no_second_action"
        page.locator("#stop").click()
        page.get_by_text("Local worker STOP active", exact=True).wait_for()
        report["local_stop_final"] = True
        page.locator('[data-page="communications"]').click()
        page.locator("#outreach").click()
        page.get_by_text("Mock draft prepared. No Gmail request made.", exact=True).wait_for()
        page.locator("#monitor").click()
        page.locator("#message").filter(
            has_text="new synthetic messages; repeat is deduplicated."
        ).wait_for()
        page.locator("#monitor").click()
        page.get_by_text("0 new synthetic messages; repeat is deduplicated.", exact=True).wait_for()
        report["mock_response_replay"] = "deduplicated"
        page.locator('[data-page="opportunities"]').click()
        page.locator("#search").fill("Ethereal")
        assert "Ethereal" in page.locator("#jobs").inner_text()
        page.get_by_role("button", name="Evidence", exact=True).first.click()
        assert "submission_authorized" in page.locator("#job-evidence").inner_text()
        report["real_catalog_search_and_evidence"] = "passed"
        page.locator('[data-page="overview"]').click()
        assert "submitted" in page.locator("#recent").inner_text()
        assert "r\u00e9sum\u00e9" in page.locator("#overview").inner_text()
        page.locator("#message").evaluate("e => e.style.display = 'none'")
        page.screenshot(path=str(ROOT / "docs/mvp_dashboard.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=str(ROOT / "docs/mvp_dashboard_mobile.png"), full_page=True)
        report["responsive_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth > innerWidth"
        )
        context.close()
        browser.close()
    (ROOT / "docs/mvp_ui_verification.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
    assert not report["errors"] and not report["external_requests"]
    assert not report["responsive_overflow"]


if __name__ == "__main__":
    main()
