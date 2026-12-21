"""Local single-use FreeHire launcher. Rehearsal never has a live transport."""

import argparse
import os
import secrets
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import httpx
from benchmark_ingestion import ROOT, database, initialize
from board_smoke import API, ORIGIN, client, provision, read, serving

# The installed Playwright bundle provides only a headless shell on this Windows host.
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
TITLE = "Python Backend Internship"
COMPANY = "Synthetic Lab"


class Tape:
    def __init__(self, fail):
        self.fail = fail
        self.calls = []

    def __call__(self, request):
        from app.workbench.freehire_pilot import ROBOTS, SEARCH

        self.calls.append((request.method, str(request.url)))
        assert not request.content and set(request.headers) <= {"host", "accept-encoding"}
        assert self.calls == [("GET", ROBOTS), ("GET", SEARCH)][: len(self.calls)]
        if len(self.calls) == 1:
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        if self.fail:
            return httpx.Response(429, headers={"Retry-After": "180"})
        rows = [
            dict(
                company=COMPANY,
                title=TITLE if i == 0 else "Engineering manager",
                source="Synthetic feed",
                description="Python",
                public_slug=f"example-{i}",
            )
            for i in range(25)
        ]
        return httpx.Response(200, json=dict(data=rows, meta=dict(total=48)))


def restricted(host):
    """Only the local Aurora shell, session check, views and scoped controls."""
    from starlette.responses import Response

    methods = {
        "PUT": {API + "/watch", API + "/bookmark"},
        "POST": {API + p for p in ("/search", "/assistant", "/boards/refresh", "/boards/cancel")},
    }

    async def app(scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            method = scope["method"]
            allowed = path in methods.get(method, set()) or (
                method == "GET"
                and (
                    path.startswith("/v2/")
                    or path == "/api/v2/session"
                    or path == API
                    or path
                    in {
                        API + p
                        for p in (
                            "/assistant",
                            "/boards",
                            "/sources",
                            "/desk",
                            "/health",
                            "/insights",
                            "/ranking",
                            "/rules",
                            "/tasks",
                        )
                    }
                )
            )
            if not allowed:
                return await Response(status_code=403)(scope, receive, send)
        await host(scope, receive, send)

    return app


def product(target, tape, accounts, approval):
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import namespace
    from app.workbench import freehire_pilot as fh
    from app.workbench.boards import BoardAccess

    engine, owner, folder = target
    key = namespace(owner)
    if tape is not None:
        access = BoardAccess.recorded([fh.candidate(True)], tape, pilot=fh.rehearsal(key))
    else:
        access = BoardAccess(
            [fh.candidate(False)],
            permitted=[fh.ID],
            enabled=True,
            pilot=fh.consume_once(key, approval),
        )
    if access.reason(access.sources[fh.ID]):
        raise ValueError("pilot_unavailable")
    return create_dashboard(
        engine,
        secrets.token_urlsafe(36),
        port=8022,
        accounts=accounts,
        principal=owner,
        storage_root=folder / "documents",
        profiles_enabled=True,
        aurora_enabled=True,
        aurora_connected=True,
        catalog=[],
        boards=access,
    )


def open_page(browser, token, width, blocked, *, recorded):
    context = browser.new_context(
        viewport={"width": width, "height": 844 if width == 390 else 980},
        has_touch=width == 390,
        service_workers="block",
        accept_downloads=False,
        color_scheme="light" if width == 390 else "dark",
        reduced_motion="reduce",
    )
    context.add_cookies(
        [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
    )

    def route(r):
        if not r.request.url.startswith(ORIGIN + "/"):
            blocked.append(True)
            return r.abort()
        r.continue_()

    context.route("**/*", route)
    context.route_web_socket("**/*", lambda ws: ws.close())
    if recorded:
        context.add_init_script(path=ROOT / "frontend/node_modules/axe-core/axe.min.js")
    page = context.new_page()
    page.on("pageerror", lambda error: blocked.append(True))
    page.set_default_timeout(15000)
    page.goto(ORIGIN + "/v2/#/discover")
    page.locator(".board-panel > summary").click()
    page.locator(".board-info select").wait_for()
    return page


def journey(browser, token, tape, width, *, launch):
    from playwright.sync_api import expect

    blocked = []
    page = open_page(browser, token, width, blocked, recorded=True)
    panel = page.locator(".board-info")

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    trigger = button("Refresh now")
    expect(panel).to_contain_text("FreeHire India")
    expect(panel).to_contain_text("Recorded · offline")
    if launch:
        assert not tape.calls
        if not tape.fail:
            follow = page.locator("summary").filter(has_text="Watchlist and source review")
            follow.click()
            page.get_by_label("Company name", exact=True).fill(COMPANY)
            button("Watch company").click()
            expect(button("Stop watching")).to_be_visible()
            follow.click()
        expect(trigger).to_be_enabled()
        assert not tape.calls
        trigger.click()
    expect(panel).to_contain_text("2 HTTP attempts")
    expect(trigger).to_be_disabled()
    expect(panel).to_contain_text("One-use search closed")
    if tape.fail:
        expect(panel).to_contain_text("Rate limited")
        expect(panel).to_contain_text("failed")
        expect(panel.locator(".counts")).to_have_count(0)
    else:
        expect(panel).to_contain_text("25 received")
        expect(panel).to_contain_text("25 valid")
        expect(panel).to_contain_text("1 qualifying internship")
        expect(panel).to_contain_text("Provider total 48")
        expect(panel).to_contain_text("bounded search")
        expect(button("Save " + TITLE + " at " + COMPANY)).to_be_visible()
        expect(page.locator(".board-panel .notices")).to_contain_text("1 recent")
        if launch:
            page.keyboard.press("Alt+j")
            page.get_by_label("Ask local assistant", exact=True).fill("Find Python internships")
            button("Ask question").click()
            expect(page.get_by_label("Messages", exact=True)).to_contain_text("sample")
            button("Close assistant").click()
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    violations = page.evaluate("""async () => (await window.axe.run(
        document.querySelector('.board-panel'))).violations.map(v=>[v.id,v.impact])""")
    assert not violations, violations
    assert len(tape.calls) == 2 and not blocked
    page.context.close()
    print(
        "Recorded panel passed", width, "failed" if tape.fail else "sample", "axe clean", flush=True
    )


def rehearse(browser, app, accounts, tokens, targets, tapes):
    from app.workbench.freehire_pilot import ID

    with client(app, tokens[0]) as a, client(app, tokens[1]) as b:
        first = read(a, "/boards")["boards"][0]
        other = read(b, "/boards")["boards"][0]
        assert first["launchOperation"] != other["launchOperation"]
        assert not a.post(API + "/export").is_success
        assert a.get(API + "/events.ics").status_code == 403
        command = dict(source=ID, operation=first["launchOperation"])
        assert b.post(API + "/boards/refresh", json=command).status_code == 409
        peer = targets[1][1]
        accounts.memberships.remove(peer)
        assert (
            b.post(
                API + "/boards/refresh", json=dict(source=ID, operation=other["launchOperation"])
            ).status_code
            == 401
        )
        accounts.memberships.add(peer)
        assert not any(t.calls for t in tapes)
        journey(browser, tokens[0], tapes[0], 1440, launch=True)
        assert not read(b)["total"] and not read(b, "/boards")["notifications"]
        assert not read(b, "/assistant")["turns"] and not tapes[1].calls
        journey(browser, tokens[1], tapes[1], 390, launch=True)
        journey(browser, tokens[0], tapes[0], 390, launch=False)
        journey(browser, tokens[1], tapes[1], 1440, launch=False)
        assert a.post(API + "/boards/refresh", json=command).json()["replayed"]
        assert len(read(a, "/boards")["notifications"]) == 1
        role = read(a)["roles"][0]
        assert not role["boardLink"] and not role["employerUrlProvided"]
        assert role["upstream"] == "Synthetic feed" and not read(b)["total"]
        assert all(len(t.calls) == 2 for t in tapes)
        assert all(len(list(t[2].glob("documents/*/br/*.json"))) == 1 for t in targets)
        print("Two isolated owners, four simulated GETs, no provider access.")


def close_pilot(product):
    """Run after host shutdown and before the temporary database is removed."""
    from app.repositories.planning import PlanningState
    from app.workbench.boards import PILOT_ID, slot

    access = product.state.boards
    attempts = None
    review = True
    try:
        with product.state.sessions() as session:
            row = session.get(PlanningState, slot(access.sources[PILOT_ID]))
            last = row.data.get("last", {}) if row else {}
            attempts = last.get("result", {}).get("attempts", None if last else 0)
            review = last.get("error") == "journal_review_required" or (
                bool(last) and last.get("status") not in {"sample", "partial", "failed"}
            )
            print("HTTP attempts", attempts if attempts is not None else "unknown")
    finally:
        if review:
            print("Outcome held for review. No retry.")
            access.pilot.flag_uncertain(attempts)


def personal(browser, token):
    from playwright.sync_api import Error

    blocked = []
    until = time.monotonic() + 600
    page = open_page(browser, token, 1440, blocked, recorded=False)
    print("Choose Refresh now once. Close the window to end private inspection.", flush=True)
    try:
        while not page.is_closed() and not blocked and time.monotonic() < until:
            page.wait_for_timeout(250)
    except Error:
        if not page.is_closed():
            raise RuntimeError("private_session_interrupted") from None


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--describe", action="store_true")
    modes.add_argument("--rehearse", action="store_true")
    modes.add_argument("--personal-once", metavar="SEPARATELY_APPROVED_FINGERPRINT")
    args = parser.parse_args()
    private = initialize()
    from app.workbench import freehire_pilot as fh

    if not CHROME.is_file():
        raise ValueError("installed_local_browser_required")
    if args.describe:
        print(fh.ID, fh.REFERENCE, fh.ROBOTS, fh.SEARCH, fh.proposal(False), sep="\n")
        print("Already used", fh.RECEIPT.exists())
        return
    if args.rehearse:
        from app.browser import passive

        def deny(*args, **kwargs):
            raise AssertionError("no external transport permitted")

        passive.public_addresses = deny
        httpx.HTTPTransport.handle_request = deny
    elif args.personal_once != fh.proposal(False) or fh.RECEIPT.exists():
        raise ValueError("exact_unused_approval_required")

    from app.dashboard.ownership import WorkspaceHost
    from app.workbench.accounts import Accounts
    from playwright.sync_api import sync_playwright

    tapes = [Tape(False), Tape(True)] if args.rehearse else [None]
    targets = []
    with ExitStack() as stack:
        for i in range(len(tapes)):
            target = stack.enter_context(database(private, 45465 + i, str(uuid4())))
            provision(target[0])
            targets.append(target)
        # The disposable migrations require the harness's inert settings placeholder.
        # The runtime and both network boundaries are credential-free.
        os.environ.pop("DISCOVERY_API_KEY", None)
        owners = [t[1] for t in targets]
        tokens = [secrets.token_urlsafe(36) for _ in owners]
        accounts = Accounts(dict(zip(tokens, owners, strict=True)).get, set(owners), enabled=True)
        products = [
            product(t, tape, accounts, args.personal_once)
            for t, tape in zip(targets, tapes, strict=True)
        ]
        if not args.rehearse:
            stack.callback(close_pilot, products[0])
        app = restricted(WorkspaceHost(accounts, products))
        with serving(app), sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=str(CHROME),
                headless=args.rehearse,
                args=[
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-sync",
                    "--disable-extensions",
                    "--disable-domain-reliability",
                    "--no-first-run",
                    "--disable-quic",
                    "--proxy-server=http://127.0.0.1:1",
                    "--proxy-bypass-list=127.0.0.1",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            try:
                if args.rehearse:
                    rehearse(browser, app, accounts, tokens, targets, tapes)
                else:
                    personal(browser, tokens[0])
            finally:
                accounts.enabled = False
                browser.close()
    if any(t[2].exists() for t in targets):
        raise RuntimeError("private_cleanup_required")
    print("Temporary workspaces removed.")


if __name__ == "__main__":
    main()
