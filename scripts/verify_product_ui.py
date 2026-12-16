"""Real loopback UI verification; sanitized screenshots, no external requests."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    token = json.loads((ROOT / "private/mvp/access.json").read_text())["token"]
    report = {
        "mode": "local_product_ui",
        "external_requests": 0,
        "errors": [],
        "screenshots": [],
        "mobile_overflow": {},
        "profile_redacted": True,
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1050}, service_workers="block"
        )

        def boundary(route):
            u = urlsplit(route.request.url)
            if u.scheme != "http" or u.netloc != "127.0.0.1:8011":
                report["external_requests"] += 1
                route.abort()
                return
            if u.path == "/api/product" and route.request.method == "GET":
                response = route.fetch()
                data = response.json()
                # Redaction is only for this screenshot browser; actual local state is unchanged.
                candidate = data["profile"].get("candidate", {})
                for field in [
                    "full_name",
                    "contact_email",
                    "candidate_ref",
                    "degree",
                    "graduation_year",
                    "residence_country",
                    "authorized_countries",
                    "skills",
                ]:
                    if field in candidate:
                        candidate[field] = {
                            "value": "Verified value (private)",
                            "status": "verified",
                        }
                for availability in data["profile"].get("availability", {}).values():
                    for value in availability.values():
                        if isinstance(value, dict) and value.get("status") == "verified":
                            value["value"] = "Private confirmed value"
                candidate["projects"] = [
                    {"value": "Verified candidate projects (details private)", "status": "verified"}
                ]
                data["profile"]["answers"] = [
                    {
                        "question": "Approved application answers",
                        "answer": {
                            "value": "Private content hidden in screenshots",
                            "status": "verified",
                        },
                        "category": "fact",
                    }
                ]
                for row in data["history"].get("outreach", []):
                    row["company"] = "Private employer"
                    row["recipient"] = "Professional contact (private)"
                    row["subject"] = "Personalized internship inquiry"
                    row["reply"] = "Private response status"
                    row["next_action"] = "Private follow-up record"
                for row in data["history"].get("applications", []):
                    row.update(
                        company="Private employer",
                        title="Recorded opportunity",
                        evidence="Private evidence reference" if row.get("evidence") else "",
                        next_action="Private next action",
                        resume="Private asset record",
                        url="https://example.invalid/private-history",
                    )
                    for key in ["assessment_date", "interview_date", "deadline"]:
                        if row.get(key):
                            row[key] = "Private recorded date"
                data["preferences"] = {}
                for package in data["packages"]:
                    if package.get("resume"):
                        package["resume"]["filename"] = "Verified résumé (private file)"
                    for answer in package.get("answers", []):
                        if answer.get("text"):
                            answer["text"] = "Private candidate answer hidden in screenshot view"
                route.fulfill(response=response, json=data)
            else:
                route.continue_()

        context.route("**/*", boundary)
        page = context.new_page()
        page.on("pageerror", lambda error: report["errors"].append(type(error).__name__))
        page.goto("http://127.0.0.1:8011/#" + token)
        page.locator("#workspace").wait_for(state="visible")
        assert page.url == "http://127.0.0.1:8011/"
        page.locator('[data-view="discover"]').click()
        page.locator("#company-filter").fill("Ethereal")
        page.locator("#discover-list .job").first.wait_for()
        assert "Potentially eligible" in page.locator("#discover-list").inner_text()
        page.locator("#discover-list button").filter(has_text="Save").first.click()
        page.get_by_role("button", name="Saved ✓", exact=True).first.wait_for()
        page.locator("#discover-list button").filter(has_text="Prepare").first.click()
        page.locator("#applications").wait_for(state="visible")
        assert "Ethereal" in page.locator("#application-cards").inner_text()
        page.locator('[data-view="discover"]').click()
        page.locator("#company-filter").fill("Vestval")
        page.locator("#discover-list button").filter(has_text="Prepare").first.click()
        page.locator("#applications").wait_for(state="visible")
        assert "Vestval" in page.locator("#application-cards").inner_text()
        page.locator('[data-view="discover"]').click()
        page.locator("#company-filter").fill("")
        assert page.locator("#discover-list .job").count() <= 8
        page.locator("#next").click()
        assert page.locator("#page-number").inner_text().startswith("2 /")
        page.locator("#previous").click()
        page.locator("#track").select_option("six_month_remote")
        page.locator("#company-filter").fill("Ethereal")
        assert "Ineligible" in page.locator("#discover-list").inner_text()
        assert page.locator("#discover-list button").filter(has_text="Prepare").is_disabled()
        page.locator("#track").select_option("summer_2027")
        page.locator("#company-filter").fill("")
        report["save_prepare_campaign_filter_pagination"] = "passed"
        for width, height, suffix in [(1440, 1050, "desktop"), (390, 844, "mobile")]:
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
                page.locator("#notice").evaluate("n => n.hidden = true")
                overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
                report["mobile_overflow"][name + "_" + suffix] = overflow
                assert not overflow, name + "_" + suffix
                path = f"docs/product_{name}_{suffix}.png"
                page.screenshot(path=str(ROOT / path), full_page=True)
                report["screenshots"].append(path)
        assert not report["errors"] and report["external_requests"] == 0
        context.close()
        browser.close()
    (ROOT / "docs/product_ui_verification.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "screenshots"}))


if __name__ == "__main__":
    main()
