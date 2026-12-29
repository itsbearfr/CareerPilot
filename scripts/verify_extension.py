"""Build the extension in a temporary private profile and test a real Aurora handoff."""

import argparse
import subprocess
from contextlib import ExitStack

from benchmark_ingestion import ROOT, initialize
from board_smoke import API, ORIGIN, serving
from extension_profile import isolated_extension
from student_identity import flags, grant, host_for, login, offline, space


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", action="store_true")
    args = parser.parse_args()
    private = initialize()
    flags()
    net = []
    offline(net)
    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import expect, sync_playwright

    subprocess.run(
        ["node", str(ROOT / "backend/tests/extension_handoff.mjs")], check=True, timeout=20
    )
    if args.contract:
        return
    with ExitStack() as stack:
        target = stack.enter_context(space(private, 0))
        grant(target, "Fictional")
        host, _ = host_for([target], [], FixtureIssuer())
        user = login(stack, host, "Fictional", target[1])
        stack.enter_context(serving(host))
        pw = stack.enter_context(sync_playwright())
        ctx, extension = stack.enter_context(isolated_extension(pw, private, headless=True))
        ctx.set_default_timeout(10000)

        def guard(route):
            url = route.request.url
            if url.startswith(ORIGIN + "/") or url.startswith("chrome-extension://"):
                return route.continue_()
            if url == "https://vacancy.invalid/role?private=removed":
                return route.fulfill(
                    content_type="text/html", body="<span>Python and SQL</span><p>Other</p>"
                )
            if url == "http://127.0.0.1:8017/mock/careerpilot":
                return route.fulfill(
                    content_type="text/html",
                    body='<form><input data-careerpilot-practice="role" type="text"></form>',
                )
            net.append(1)
            return route.abort()

        ctx.route("**/*", guard)
        ctx.route_web_socket("**/*", lambda ws: ws.close())
        ctx.add_cookies(
            [
                dict(
                    name="cp_local",
                    value=user.cookies.get("cp_local"),
                    url=ORIGIN,
                    httpOnly=True,
                    sameSite="Strict",
                )
            ]
        )
        app = ctx.new_page()
        app.goto(ORIGIN + "/v2/#/companies")
        app.get_by_text("Watchlist and source review", exact=False).first.click()
        area = app.locator(".extension-review")
        area.locator("summary").click()
        popup = ctx.new_page()
        popup.goto(extension + "capture.html")
        source = ctx.new_page()
        source.goto("https://vacancy.invalid/role?private=removed#fragment")
        source.evaluate(
            "()=>window.getSelection().selectAllChildren(document.querySelector('span'))"
        )
        capture = popup.evaluate(
            "async()=> (await import('./logic.mjs')).selectedListing.toString()"
        )
        selected = source.evaluate("(" + capture + ")")
        assert selected == ["https://vacancy.invalid/role", "Python and SQL"]
        source.close()
        for key, value in dict(
            address="https://vacancy.invalid/role",
            company="Studio Example",
            role="Backend intern",
            selection="Python and SQL",
        ).items():
            popup.locator("#" + key).fill(value)
        popup.locator("#save").click()
        popup.locator("summary").click()

        def offer():
            popup.locator("#issue").click()
            popup.wait_for_function("()=>document.querySelector('#link').value.length===69")
            return popup.locator("#link").input_value()

        def receive(code):
            area.get_by_label("Single-use handoff code").fill(code)
            area.get_by_role("button", name="Review selection").click()

        def count():
            return len(user.get(API + "/sources").json()["notices"])

        code = offer()
        popup.locator("#revoke").click()
        expect(popup.locator("#notice")).to_contain_text("discarded")
        receive(code)
        expect(area.get_by_role("alert")).to_be_visible()
        code = offer()
        receive(code)
        expect(area).to_contain_text("Python and SQL")
        assert not count()
        area.get_by_role("button", name="Save this listing").click()
        expect(area.get_by_role("status")).to_contain_text("Listing saved")
        assert count() == 1
        receive(code)
        expect(area.get_by_role("alert")).to_be_visible()
        assert count() == 1
        print(
            "Packaged MV3 worker and popup, revoke, manual preview, save and replay passed",
            flush=True,
        )
        practice = ctx.new_page()
        practice.goto("http://127.0.0.1:8017/mock/careerpilot")
        practice.evaluate("""()=>{
            window.submitted=0
            document.querySelector('form').onsubmit=e=>{e.preventDefault();window.submitted++}
        }""")
        popup.locator("#assist").click()
        expect(popup.locator("#preview")).to_have_text("Backend intern")
        expect(popup.locator("#cancel")).to_be_focused()
        popup.locator("#cancel").press("Enter")
        expect(popup.locator("#notice")).to_contain_text("Cancelled")
        expect(popup.locator("#apply")).to_be_hidden()
        assert practice.locator("input").input_value() == ""
        assert not practice.evaluate("window.submitted")
        popup.locator("#assist").click()
        popup.locator("#role").fill("Another role")
        expect(popup.locator("#apply")).to_be_hidden()
        function = popup.evaluate("async()=> (await import('./logic.mjs')).fillPractice.toString()")
        assert practice.evaluate("(" + function + ")", "Backend intern")
        assert practice.locator("input").input_value() == "Backend intern"
        assert not practice.evaluate("window.submitted")
        assert not net
    print("Practice field function on mock page. Zero submissions and external attempts.")


if __name__ == "__main__":
    main()
