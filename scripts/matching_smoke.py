"""Disposable synthetic matching journey and opt-in loopback demo."""

import argparse
import json
import secrets
from contextlib import ExitStack
from datetime import UTC, datetime
from unittest.mock import patch

import httpx
from benchmark_ingestion import ROOT, database, initialize
from board_smoke import API, ORIGIN, client, provision, read, serving

QUESTION = (
    "Find remote AI or backend internships open to India "
    "for 2028 graduates paying at least ₹25,000 per month"
)
NOW = datetime(2026, 12, 22, 8, tzinfo=UTC)


def application(stack, targets, jobs):
    from app.browser import passive
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import WorkspaceHost
    from app.workbench.accounts import Accounts

    def deny(*a, **kw):
        raise AssertionError("Offline only")

    stack.enter_context(patch.object(passive, "public_addresses", deny))
    stack.enter_context(patch.object(httpx.HTTPTransport, "handle_request", deny))
    stack.enter_context(patch("app.workbench.ranking.clock", return_value=NOW))
    owners = [o for _, o, _ in targets]
    tokens = [secrets.token_urlsafe(36) for _ in targets]
    accounts = Accounts(dict(zip(tokens, owners, strict=True)).get, set(owners), enabled=True)
    apps = [
        create_dashboard(
            engine,
            secrets.token_urlsafe(36),
            port=8022,
            accounts=accounts,
            principal=owner,
            storage_root=folder / "documents",
            profiles_enabled=True,
            aurora_enabled=True,
            aurora_connected=True,
            catalog=jobs if i == 0 else [],
        )
        for i, (engine, owner, folder) in enumerate(targets)
    ]
    return WorkspaceHost(accounts, apps), tokens


def journey(browser, token, width, theme, demo):
    from playwright.sync_api import expect

    ctx = browser.new_context(
        viewport=dict(width=width, height=860),
        service_workers="block",
        reduced_motion="reduce",
        color_scheme=theme,
        has_touch=width == 390,
    )
    ctx.add_cookies(
        [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
    )
    ctx.add_init_script("localStorage.setItem('aurora:theme'," + json.dumps(theme) + ")")
    blocked = []

    def guard(route):
        if route.request.url.startswith(ORIGIN + "/"):
            return route.continue_()
        blocked.append(True)
        return route.abort()

    ctx.route("**/*", guard)
    ctx.route_web_socket("**/*", lambda ws: ws.close())
    ctx.add_init_script(path=ROOT / "frontend/node_modules/axe-core/axe.min.js")
    page = ctx.new_page()
    page.set_default_timeout(12000)
    page.on("pageerror", lambda e: blocked.append(str(e)[:100]))
    page.goto(ORIGIN + "/v2/#/discover")
    page.get_by_placeholder("Search roles, locations or companies").fill(QUESTION)
    box = page.locator(".refine")

    def expand():
        box.locator(":scope > summary").press("Enter")

    def click(label, target=box):
        target.get_by_role("button", name=label, exact=True).click()

    expand()
    click("Use search box criteria")
    expect(box.get_by_label("Minimum pay")).to_have_value("25000")
    if demo:
        print("Synthetic only. Close the tab to discard this workspace.", flush=True)
        page.wait_for_event("close", timeout=0)
        return
    label = "India " + theme
    box.get_by_label("Save as").fill(label)
    click("Check matches")
    expect(box.get_by_text("Matches · 4", exact=True)).to_be_visible()
    click("Preview inactive rule")
    expect(box.get_by_text("Inactive preview · 0 sends")).to_be_visible()
    decisions = box.locator(".decision")
    for i in (0, 1):
        row = decisions.nth(i)
        row.locator("summary").click()
        click("Compare role", row)
    expect(box.locator(".pair h3")).to_have_count(2)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    errors = page.evaluate("""async () => (await axe.run(document.querySelector('.refine')))
        .violations.map(v=>[v.id,v.nodes[0].target])""")
    assert not errors, errors
    click("relevant", decisions.first)
    click("Undo feedback", decisions.first)
    expect(box.get_by_text("Feedback removed.")).to_be_visible()
    page.reload()
    expand()
    click(label)
    expect(box.get_by_label("Minimum pay")).to_have_value("25000")
    click("Check matches")
    expect(box.get_by_text("Matches · 4", exact=True)).to_be_visible()
    page.keyboard.press("Alt+j")
    for prompt in (QUESTION, "Compare the first two", "Prepare a CV for the second"):
        page.get_by_label("Ask local assistant", exact=True).fill(prompt)
        with page.expect_response(
            lambda r: r.url.endswith(API + "/assistant") and r.request.method == "POST"
        ) as res:
            click("Ask question", page)
        assert res.value.ok
    expect(page.get_by_text("CV preview for", exact=False).first).to_be_visible()
    assert not blocked, blocked
    ctx.close()
    print("Matched, previewed, compared, restored, chat and axe passed", width, theme, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    demo = parser.parse_args().demo
    private = initialize()
    from app.workbench.samples import catalogue, seed
    from playwright.sync_api import sync_playwright

    with ExitStack() as stack:
        targets = []
        for i in range(2):
            target = stack.enter_context(database(private, 45471 + i, "matching" + str(i)))
            provision(target[0])
            targets.append(target)
        host, tokens = application(stack, targets, catalogue())
        with client(host, tokens[0]) as a:
            seed(a)
        with serving(host), sync_playwright() as p:
            browser = p.chromium.launch(
                headless=not demo,
                executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe"
                if demo
                else None,
            )
            try:
                journey(browser, tokens[0], 1440, "dark", demo)
                if not demo:
                    journey(browser, tokens[0], 390, "light", False)
            finally:
                browser.close()
        if not demo:
            with client(host, tokens[0]) as a, client(host, tokens[1]) as other:
                assert len(read(a, "/ranking")["saved"]) == 2
                assert not read(a, "/ranking")["feedback"]
                state = read(other, "/ranking")
                assert not any(state[k] for k in ("recent", "saved", "feedback"))
                host.accounts.memberships.remove(targets[0][1])
                assert a.get(API + "/ranking").status_code == 401
    print("Disposable matching clusters removed.")


if __name__ == "__main__":
    main()
