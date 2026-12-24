"""Prove the authenticated NDJSON route and revoke membership mid-response."""

from contextlib import ExitStack
from threading import Event
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from outreach_smoke import context
from student_identity import flags, grant, host_for, login, offline, space


def main():
    private = initialize()
    flags()
    net = []
    offline(net)
    from app.dashboard import aurora_assistant as api
    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import expect, sync_playwright

    with ExitStack() as stack:
        a, b = [stack.enter_context(space(private, i)) for i in range(2)]
        for target, name in [(a, "Owner"), (b, "Reader")]:
            grant(target, name)
        grant(a, "Reader", "member")
        host, _ = host_for([a, b], [], FixtureIssuer())
        owner = login(stack, host, "Owner", a[1])
        member = login(stack, host, "Reader", a[1])
        own = login(stack, host, "Reader", b[1])
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        gate = Event()
        seen = Event()
        emitted = []
        original = api.frames

        def delayed(*args):
            for index, chunk in enumerate(original(*args)):
                emitted.append(index)
                yield chunk
                if not index:
                    seen.set()
                    assert gate.wait(20)

        def ask(user):
            ctx = context(browser, user.cookies.get("cp_local"), 1440, net)
            stack.callback(ctx.close)
            p = ctx.new_page()
            p.goto(ORIGIN + "/v2/")
            p.get_by_role("button", name="Ask assistant", exact=True).click()
            box = p.get_by_role("dialog", name="Local assistant")
            prompt = box.get_by_label("Ask local assistant", exact=True)
            prompt.fill("My profile")
            with p.expect_response(
                lambda r: r.url.endswith("/assistant") and r.request.method == "POST"
            ) as info:
                prompt.press("Enter")
            assert info.value.headers["content-type"].startswith("application/x-ndjson")
            return p, box, info.value

        with patch.object(api, "frames", delayed):
            try:
                page, box, reply = ask(owner)
                assert seen.wait(8)
                expect(box.locator(".partial-reply")).to_be_visible()
                next_question = box.get_by_label("Ask local assistant", exact=True)
                next_question.fill("Compare the first two")
            finally:
                gate.set()
        expect(box.locator(".partial-reply")).to_have_count(0)
        expect(next_question).to_have_value("Compare the first two")
        expect(box.get_by_role("button", name="Ask question", exact=True)).to_be_enabled()
        seen.clear()
        gate.clear()
        emitted.clear()
        expect(box.locator(".question").last).to_have_text("My profile")
        assert b'"result"' in reply.body() and b'"delta"' in reply.body()
        assert len(owner.get(API + "/assistant").json()["turns"]) == 1
        print("Owner stream completed", flush=True)
        with patch.object(api, "frames", delayed):
            try:
                page, box, response = ask(member)
                assert seen.wait(8)
                expect(box.locator(".partial-reply")).to_be_visible()
                grant(a, "Reader", "removed")
            finally:
                gate.set()
            expect(page.locator(".partial-reply")).to_have_count(0)
            assert member.get(API + "/assistant").status_code == 401
            assert len(emitted) == 1
        assert len(owner.get(API + "/assistant").json()["turns"]) == 2
        assert own.get(API + "/assistant").json()["turns"] == []
        print("Revoked after first frame. No receipt delivered. Owner retained committed turn.")
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
