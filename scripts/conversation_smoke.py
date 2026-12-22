"""Loopback-only Aurora conversation demo. No provider clients or outbound traffic."""

import argparse
import json
import multiprocessing
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from benchmark_ingestion import ROOT, database, initialize
from board_smoke import ORIGIN, client, provision, read, serving
from matching_smoke import NOW, application

FIND = (
    "Find remote AI or backend internships paying at least ₹25,000 a month "
    "and open to 2028 graduates in India."
)
FOLLOW = "Show the ones with unknown pay separately. Which roles actually mention Python?"
COMPARE = "Compare the first two matches and explain which one fits my projects better."
PREVIEW = (
    "Prepare a CV for the second one and draft an enquiry about the start date. "
    "Don't send anything."
)
CORRECT = "Where did you get that claim about my Redis experience?"
GAPS = "What’s still missing before I can apply?"


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


def fixtures():
    from app.workbench.samples import catalogue

    rows = catalogue()
    rows[0].update(route="email", accepts_enquiries=True)
    rows[1].update(description="Python SQL", route="portal_only")
    return rows


def check(browser, host, token, rows, width, reopen, demo):
    from playwright.sync_api import expect

    theme = "dark" if width > 600 else "light"
    ctx = browser.new_context(
        viewport={"width": width, "height": 880},
        service_workers="block",
        reduced_motion="reduce",
        color_scheme=theme,
        has_touch=width == 390,
    )
    ctx.add_cookies(
        [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
    )
    ctx.add_init_script("localStorage.setItem('aurora:theme'," + json.dumps(theme) + ")")
    ctx.add_init_script(path=ROOT / "frontend/node_modules/axe-core/axe.min.js")
    errors = []

    def guard(route):
        if route.request.url.startswith(ORIGIN + "/"):
            return route.continue_()
        errors.append("external")
        return route.abort()

    ctx.route("**/*", guard)
    ctx.route_web_socket("**/*", lambda ws: ws.close())
    p = ctx.new_page()
    p.set_default_timeout(12000)
    p.on("pageerror", lambda _: errors.append("script"))
    p.goto(ORIGIN + "/v2/")
    box = p.get_by_role("dialog", name="Local assistant")

    def click(name, within=box):
        within.get_by_role("button", name=name, exact=True).click()

    def ask(q):
        prompt = box.get_by_label("Ask local assistant", exact=True)
        expect(box.get_by_text("Updating conversation…", exact=False)).to_have_count(0)
        prompt.fill(q)
        prompt.press("Enter")
        expect(box.locator(".question").last).to_have_text(q)
        expect(box.get_by_text("Updating conversation…", exact=False)).to_have_count(0)

    title = "India search " + str(width)
    command = p.get_by_label("Search local opportunities", exact=True)
    expect(command).to_be_visible()
    if demo:
        command.fill(FIND)
        print("Fictional workspace. Choose Ask assistant. Close the tab to discard.", flush=True)
        p.wait_for_event("close", timeout=0)
        return
    if reopen:
        p.keyboard.press("Alt+j")
        click("Conversation history")
        click(title)
        ask(GAPS)
        expect(box.locator(".line").last).to_contain_text("Redis")
        expect(box.locator(".line").last).to_contain_text("Start date unknown")
        click("New conversation")
        expect(box.get_by_label("Remove context")).to_have_count(0)
        ask("Prepare a CV for the second")
        expect(box.locator(".line").last).to_contain_text("search")
    else:
        command.fill(FIND)
        click("Ask assistant", p)
        expect(box.get_by_text("Matches · 4", exact=True)).to_be_visible()
        if width > 600:
            click("Expand assistant")
            click("Dock assistant")
        click("Rename")
        box.get_by_label("Conversation title").fill(title)
        click("Save title")
        expect(box.get_by_label("Conversation title")).to_have_count(0)
        ask(FOLLOW)
        expect(box.get_by_text("Missing evidence · 7", exact=True).last).to_be_visible()
        ask(COMPARE)
        expect(box.locator(".line").last).to_contain_text("project")
        rows.reverse()
        ask(PREVIEW)
        expect(box.locator(".draft")).to_contain_text("Example monthly")
        expect(box.locator(".draft")).to_contain_text("start date")
        box.get_by_text("Check evidence", exact=True).last.click()
        click(
            "View Backend Engineering Internship · Example monthly", box.locator(".evidence").last
        )
        click("Back to conversation")
        ask(CORRECT)
        expect(box.locator(".line").last).to_contain_text("no confirmed evidence")
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        violations = box.evaluate("""async el => (await axe.run(el)).violations
            .map(v=>[v.id,v.nodes[0].target])""")
        assert not violations, violations
        with client(host, token) as c:
            turns = read(c, "/assistant")["turns"]
            target = turns[-5]["roleKeys"][1]
            assert turns[-2]["context"]["key"] == target
            assert len({t["id"] for t in turns}) == len(turns)
            assert not turns[-2]["draft"]["recipient"]
    assert not errors, errors
    ctx.close()
    print(
        "Browser",
        width,
        "reopened" if reopen else "search, reorder, preview, evidence and axe",
        flush=True,
    )


def serve(target, reopen, demo):
    from app.workbench.samples import seed
    from playwright.sync_api import sync_playwright

    rows = fixtures()
    if reopen:
        rows.reverse()
    with ExitStack() as stack:
        stack.enter_context(patch("app.dashboard.aurora_assistant.datetime", Frozen))
        host, tokens = application(stack, [target], rows)
        if not reopen:
            with client(host, tokens[0]) as c:
                seed(c)
        with serving(host), sync_playwright() as p:
            browser = p.chromium.launch(
                headless=not demo,
                executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe"
                if demo
                else None,
            )
            try:
                for width in [1440] if demo else [1440, 390]:
                    if not reopen:
                        rows[:] = fixtures()
                    check(browser, host, tokens[0], rows, width, reopen, demo)
            finally:
                browser.close()


def restart(url, owner, folder):
    initialize()
    from app.dashboard.ownership import namespace, verify_database
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    assert url.host == "127.0.0.1" and url.port == 45482
    engine = create_engine(url, hide_parameters=True)
    try:
        with Session(engine) as s:
            assert Path(s.scalar(text("show data_directory"))).resolve() == folder / "data"
            assert s.execute(
                text(
                    "SELECT current_database(),current_user,pg_get_userbyid(datdba),"
                    "shobj_description(oid,'pg_database') FROM pg_database "
                    "WHERE datname=current_database()"
                )
            ).one() == (
                "careerpilot_test",
                "phase0_test",
                "phase0_test",
                "careerpilot-phase0-disposable",
            )
            verify_database(s, namespace(owner))
        serve((engine, owner, folder), True, False)
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    demo = parser.parse_args().demo
    private = initialize()
    with database(private, 45482, "conversations") as target:
        engine, owner, folder = target
        provision(engine)
        serve(target, False, demo)
        if not demo:
            engine.dispose()
            process = multiprocessing.get_context("spawn").Process(
                target=restart, args=(engine.url, owner, folder)
            )
            process.start()
            process.join(100)
            assert process.exitcode == 0
    print("Conversation workspace removed.")


if __name__ == "__main__":
    main()
