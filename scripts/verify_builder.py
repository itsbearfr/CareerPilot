"""Disposable Aurora editor round trip. All input and output stays local."""

import os
from contextlib import ExitStack
from datetime import datetime

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, client, serving
from outreach_smoke import context, isolated
from studio_smoke import host_for

MAIN = (
    "Every weekday at 8 AM India time, find remote AI and backend "
    "internships open to students in India graduating in 2028. "
    "Require at least ₹25,000 per month. "
    "Exclude companies I contacted in the last 30 days. "
    "Prepare drafts for my best five matches and let me review them."
)
NOW = datetime.fromisoformat("2027-01-08T02:29:00+00:00")


def builder(page, folder, width):
    from playwright.sync_api import expect

    page.goto(ORIGIN + "/v2/")
    box = page.get_by_role("dialog", name="Local assistant")
    command = page.get_by_label("Search local opportunities", exact=True)
    command.fill(MAIN)
    page.get_by_role("button", name="Ask assistant", exact=True).click()
    expect(box).to_contain_text("Which drafts")

    def ask(text):
        field = box.get_by_label("Ask local assistant", exact=True)
        field.fill(text)
        field.press("Enter")
        expect(box.locator(".question").last).to_have_text(text)

    def edit():
        box.get_by_role("link", name="Open Automations").last.click()
        expect(page.get_by_label("Result cap")).to_be_visible()

    ask("Unsent enquiry drafts for review")
    expect(box.locator(".line").last).to_contain_text("up to 5 unsent enquiries")
    edit()
    region = page.locator(".automations")

    def button(name):
        region.get_by_role("button", name=name, exact=True).click()

    button("Review in chat")
    expect(box.locator(".question").last).to_have_text("Review my edited automation")
    ask("Make that Tuesday and Thursday at 9:30 and only three drafts")
    expect(box.locator(".line").last).to_contain_text("Tue, Thu at 09:30")
    edit()
    expect(page.get_by_label("Result cap")).to_have_value("3")
    expect(page.get_by_label("Minimum INR per month")).to_have_value("25000")
    button("Preview rule")
    expect(region).to_contain_text("R5 · 4 matches · 7 review · 8 excluded")
    expect(region).to_contain_text("held · 4")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    errors = region.evaluate(
        "async el=>(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])"
    )
    assert not errors, errors
    page.screenshot(path=folder / f"editor-{width}.png", full_page=True)
    button("Save inactive")
    expect(region).to_contain_text("v1 · inactive")
    page.goto(ORIGIN + "/v2/#/automations")
    page.reload()
    expect(region).to_contain_text("v1 · inactive")
    button("Revise")
    button("Preview rule")
    expect(region.get_by_role("button", name="Save inactive")).to_be_visible()
    page.get_by_label("Hour", exact=True).fill("10")
    expect(region.get_by_role("button", name="Save inactive")).to_have_count(0)
    print(width, "editor, chat, keyboard, preview, inactive reload, stale edit and axe passed")


def main():
    from playwright.sync_api import sync_playwright

    private = initialize()
    from app.workbench.samples import catalogue, seed

    os.environ["CAREERPILOT_AUTOMATIONS"] = "1"
    network = []
    from benchmark_ingestion import evidence_root

    folder = evidence_root(private, "v2-r10")
    folder.mkdir(exist_ok=True)
    for width in (1440, 390):
        with ExitStack() as stack:
            targets = [
                stack.enter_context(isolated(private, network, 45464 + i, "rules" + str(i)))
                for i in range(2)
            ]
            host, tokens, apps = host_for(stack, targets, catalogue(), network)
            apps[0].state.automation_clock = lambda: NOW
            c = stack.enter_context(client(host, tokens[0]))
            other = stack.enter_context(client(host, tokens[1]))
            seed(c)
            stack.enter_context(serving(host))
            pw = stack.enter_context(sync_playwright())
            web = pw.chromium.launch()
            stack.callback(web.close)
            ctx = context(web, tokens[0], width, network)
            page = ctx.new_page()
            page.on("pageerror", lambda _: network.append("script"))
            builder(page, folder, width)
            assert not other.get(API + "/automations").json()["rules"]
            assert not c.get(API + "/outreach").json()["items"]
            assert not c.get(API + "/jobs").json()["jobs"]
            assert not network, network
    print("External attempts", len(network))


if __name__ == "__main__":
    main()
