"""Synthetic, loopback-only connected journey. The caller owns the disposable cluster."""

from datetime import UTC, datetime
from threading import Thread
from time import monotonic, sleep

import uvicorn
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8017/"


def run(app, token, referrals):
    from app.profiles import schemas as m

    profiles = app.state.profiles
    profile = profiles.create(m.New(timezone="Asia/Kolkata"))
    edit = profiles.change(
        m.Edit(expected_version=profile.version, claims=[m.Claim(kind="skill", value="Python")])
    )
    profiles.change(
        m.Review(
            expected_version=edit.version,
            decisions=[
                m.Decision(id=f.id, action="confirm") for f in edit.facts if f.status == "proposed"
            ],
        )
    )
    app.state.catalog = [
        dict(
            title="Backend Intern",
            company="Sample Studio",
            work_mode="remote",
            stipend="unknown",
            location="India",
            description="Python developer",
            application_url="https://local.invalid/demo",
            matching=[],
            observed_at=datetime.now(UTC).isoformat(),
            required_skills=["Python"],
            source="Synthetic test",
        )
    ]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=8017, access_log=False, log_level="warning")
    )
    worker = Thread(target=server.run, daemon=True)
    worker.start()
    try:
        timeout = monotonic() + 25
        while not server.started:
            if not worker.is_alive() or monotonic() > timeout:
                raise RuntimeError("demo_startup")
            sleep(0.1)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context(service_workers="block")
                errors = []

                def guard(route):
                    if route.request.url.startswith(BASE):
                        route.continue_()
                    else:
                        errors.append("external_request")
                        route.abort()

                context.route("**/*", guard)
                page = context.new_page()
                page.on("pageerror", lambda e: errors.append("browser_error"))
                page.on(
                    "response", lambda r: errors.append("http_error") if r.status >= 400 else None
                )
                page.goto(BASE + "#" + token)
                page.locator("#workspace").wait_for()
                journey(page, referrals)
                if errors:
                    raise RuntimeError("unexpected_request_or_error")
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(15)


def journey(page, referrals):
    def btn(name):
        return page.get_by_role("button", name=name, exact=True).first

    def click(name):
        btn(name).click()

    def field(name):
        return page.get_by_label(name, exact=True).first

    def visit(name):
        page.goto(BASE + "v2/#/" + name)

    def layout():
        for width in (1440, 1152, 960, 720, 390, 320):
            page.set_viewport_size(dict(width=width, height=840))
            page.wait_for_timeout(100)
            if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                raise RuntimeError("overflow")
        page.set_viewport_size(dict(width=1440, height=900))

    visit("companies")
    page.locator("summary").filter(has_text="Watchlist and source").first.click()
    field("Company name").fill("Sample Horizons")
    click("Watch company")
    btn("Stop watching").wait_for()
    field("Internship title").fill("Backend Internship")
    field("Public listing URL").fill("https://public.example.invalid/vacancies/23")
    click("Preview import")
    click("Confirm reviewed import")
    page.get_by_text("Reviewed listings recorded").first.wait_for()
    visit("discover")
    page.locator(".refine summary").first.click()
    page.locator(".refine input").first.fill("Backend")
    click("Check matches")
    page.locator(".refine summary").filter(has_text="Sample Horizons").first.wait_for()
    layout()
    visit("desk")
    page.locator(".desk select").first.select_option(index=1)
    click("Preview draft")
    click("Keep in review queue")
    page.get_by_text("Review queue · 1", exact=True).wait_for()
    layout()
    click("Studio")
    click("Compare evidence")
    page.locator(".pair input").last.check()
    with page.expect_download() as file:
        click("Download PDF")
    if not file.value.path().read_bytes().startswith(b"%PDF"):
        raise RuntimeError("pdf")
    layout()
    click("Rules")
    click("Interpret request")
    click("Preview rule")
    click("Save inactive")
    click("simulate")
    page.get_by_text("0 sends", exact=False).first.wait_for()
    click("pause")
    btn("resume").wait_for()
    layout()
    click("Insights")
    click("Prepare for selected opportunity")
    page.get_by_text("Day 1", exact=False).first.wait_for()
    layout()
    if referrals:
        click("Referrals")
        field("Contact alias").fill("Sample contact")
        field("Company").fill("Sample Horizons")
        field("How consent was provided").fill("Synthetic test")
        page.locator(".desk input[type=checkbox]").check()
        click("Record consent")
        click("Record opt-out")
        page.get_by_text("Opted out", exact=True).wait_for()
    elif btn("Referrals").count():
        raise RuntimeError("referrals_flag")
    print("Synthetic connected journey passed. No external requests.")
