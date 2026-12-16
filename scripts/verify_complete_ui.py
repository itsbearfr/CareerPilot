"""Authenticated local UI checks with privacy-safe response projections for screenshots."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get("CAREERPILOT_UI_TEST_PORT", "8013"))
if PORT not in range(8011, 8021):
    raise ValueError("local_test_port_required")
ORIGIN = f"http://127.0.0.1:{PORT}"


def main():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    token = json.loads((ROOT / f"private/mvp-{PORT}/access.json").read_text())["token"]
    report = {
        "errors": [],
        "external_requests": 0,
        "overflow": {},
        "screenshots": [],
        "sanitized_demo": True,
        "external_actions": 0,
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000}, service_workers="block"
        )

        def boundary(route):
            u = urlsplit(route.request.url)
            if u.scheme != "http" or u.netloc != f"127.0.0.1:{PORT}":
                report["external_requests"] += 1
                route.abort()
                return
            if route.request.method == "GET" and u.path in {"/api/product", "/api/workflows"}:
                response = route.fetch()
                data = response.json()
                if u.path == "/api/product":
                    data["profile"] = {
                        "candidate": {
                            "full_name": {"value": "Demo candidate", "status": "verified"},
                            "skills": {
                                "value": ["Python", "SQL", "Machine learning"],
                                "status": "verified",
                            },
                            "projects": [],
                        },
                        "availability": {},
                        "answers": [],
                        "resumes": {"ai": "Verified private asset", "sde": "Awaiting verification"},
                    }
                    data["history"] = {"applications": [], "outreach": [], "drafts": []}
                    data["preferences"] = {}
                    data["preference_versions"] = []
                    for package in data["packages"]:
                        package["candidate_facts"] = {}
                        if package.get("resume"):
                            package["resume"]["filename"] = "Verified AI resume.pdf"
                        for a in package.get("answers", []):
                            if a.get("text") is not None:
                                a["text"] = "Private approved answer (hidden)"
                else:
                    data["assisted"] = []
                    data["responses"] = []
                    data["deadlines"] = []
                    for w in data["writing"]:
                        w["text"] = "Approved candidate facts are hidden in this demonstration."
                route.fulfill(response=response, json=data)
            else:
                route.continue_()

        context.route("**/*", boundary)
        page = context.new_page()
        page.on("pageerror", lambda e: report["errors"].append(str(e)))
        page.goto(ORIGIN + "/#" + token)
        page.locator("#workspace").wait_for(state="visible")
        page.get_by_role("heading", name="Your application workspace").wait_for(state="attached")
        page.locator('[data-view="discover"]').click()
        page.locator("#company-filter").fill("Vestval")
        page.locator("#discover-list .job").first.wait_for()
        page.locator("#discover-list").get_by_role(
            "button", name="Prepare", exact=True
        ).first.click()
        page.locator("#applications").wait_for(state="visible")
        page.get_by_role("heading", name="Human-assisted applications").wait_for(state="visible")
        assert page.locator("#applications").get_by_text("Vestval", exact=False).count() > 0
        page.locator('[data-view="settings"]').click()
        page.get_by_role("button", name="Rank captured internships locally").click()
        page.get_by_role("heading", name="Semantic recommendations", include_hidden=True).wait_for(
            state="attached"
        )
        page.locator('[data-view="discover"]').click()
        page.get_by_role("heading", name="Semantic recommendations").wait_for(state="visible")
        page.locator("#company-filter").fill("Drivetrain")
        assert page.locator("#discover-list .job").count() >= 1
        report["prepare_semantic_and_new_sources"] = "passed"
        for width, height, size in [(1440, 1000, "desktop"), (390, 844, "mobile")]:
            page.set_viewport_size({"width": width, "height": height})
            for name in [
                "home",
                "discover",
                "applications",
                "outreach",
                "calendar",
                "profile",
                "settings",
            ]:
                page.locator(f'[data-view="{name}"]').click()
                page.locator("#notice").evaluate("n=>n.hidden=true")
                overflow = page.evaluate("document.documentElement.scrollWidth>innerWidth")
                report["overflow"][name + "_" + size] = overflow
                assert not overflow, name + "_" + size
                if name in {"home", "applications", "settings"}:
                    file = "docs/product_complete_" + name + "_" + size + ".png"
                    page.screenshot(path=str(ROOT / file), full_page=False)
                    report["screenshots"].append(file)
        # Drain intercepted local requests before disposing the request context. Closing it
        # mid-fetch would print a Playwright call log containing the local session cookie.
        context.unroute_all(behavior="wait")
        assert not report["errors"] and not report["external_requests"]
        browser.close()
    (ROOT / "docs/product_complete_ui.json").write_text(json.dumps(report, indent=2), "utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "screenshots"}))


if __name__ == "__main__":
    main()
