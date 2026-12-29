"""Prove the authenticated NDJSON route and revoke membership mid-response."""

from contextlib import ExitStack
from threading import Event
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from outreach_smoke import context
from student_identity import flags, grant, host_for, login, offline, space


def parallel_turns(stack, host, apps, targets):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4

    from app.workbench.tools import Options

    endpoint = API + "/assistant"
    operation = str(uuid4())
    payloads = []
    evidence = [[], []]
    gate = Barrier(3)
    release = Event()

    def bind(index):
        def propose(value):
            evidence[index].append(value)
            gate.wait(20)
            assert release.wait(20)
            return value

        return Options(propose=propose)

    users = []
    for i, (target, actor) in enumerate(zip(targets, ("Owner", "Reader"), strict=True)):
        c = login(stack, host, actor, target[1])
        users.append(c)
        snapshot = c.get(API).json()
        payloads.append(
            dict(
                text=f"My profile SECRET-MARKER-{i} https://test.invalid/{i}",
                profileVersion=snapshot["profileVersion"],
                version=snapshot["version"],
                thread="synthetic-parallel-thread",
                operation=operation,
            )
        )
        apps[i].state.assistant_options = bind(i)

    duplicate = login(stack, host, "Owner", targets[0][1])
    with ThreadPoolExecutor(2) as pool:
        futures = [
            pool.submit(c.post, endpoint, json=v) for c, v in zip(users, payloads, strict=True)
        ]
        try:
            gate.wait(20)
            assert duplicate.post(endpoint, json=payloads[0]).status_code == 409
        finally:
            release.set()
        for i, future in enumerate(futures):
            answer = future.result(timeout=20)
            answer.raise_for_status()
            assert users[i].post(endpoint, json=payloads[i]).json() == answer.json()
            assert len(evidence[i]) == 1
            assert all(
                key not in evidence[i][0] for key in ("SECRET-MARKER", "test.invalid", operation)
            )
            assert f"SECRET-MARKER-{1 - i}" not in users[i].get(endpoint).text
            assert f"SECRET-MARKER-{i}" in users[i].get(endpoint).text
            del apps[i].state.assistant_options
    print("Two accounts, one proposal per account, concurrent duplicate denied and replay served")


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
        host, apps = host_for([a, b], [], FixtureIssuer())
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
        storage = page.evaluate("JSON.stringify([localStorage,sessionStorage,document.cookie])")
        assert owner.cookies.get("cp_local") not in storage
        assert "My profile" not in storage and "Compare the first two" not in storage
        print("Owner stream completed", flush=True)
        with patch.object(api, "frames", delayed):
            try:
                page, box, response = ask(member)
                assert seen.wait(8)
                expect(box.locator(".partial-reply")).to_be_visible()
                pending = box.get_by_label("Ask local assistant", exact=True)
                pending.fill("Upcoming interviews")
                pending.press("Enter")
                expect(box).to_contain_text("Waiting for this reply")
                grant(a, "Reader", "removed")
            finally:
                gate.set()
            expect(page.locator(".partial-reply")).to_have_count(0)
            assert member.get(API + "/assistant").status_code == 401
            assert len(emitted) == 1
        assert len(owner.get(API + "/assistant").json()["turns"]) == 2
        assert own.get(API + "/assistant").json()["turns"] == []
        print("Revoked after first frame. No receipt delivered. Owner retained committed turn.")
        # A submitted follow-up can wait on the same thread only while its
        # text is unchanged and the preceding turn has not failed.
        for alter in (True, False):
            count = len(owner.get(API + "/assistant").json()["turns"])
            seen.clear()
            gate.clear()
            emitted.clear()
            with patch.object(api, "frames", delayed):
                try:
                    current, panel, _ = ask(owner)
                    assert seen.wait(8)
                    expect(panel.locator(".partial-reply")).to_be_visible()
                    field = panel.get_by_label("Ask local assistant", exact=True)
                    field.fill("Upcoming interviews")
                    field.press("Enter")
                    field.press("Enter")
                    expect(panel).to_contain_text("Waiting for this reply")
                    if alter:
                        field.fill("Keep this unsent")
                finally:
                    gate.set()
            expect(panel.locator(".partial-reply")).to_have_count(0)
            if alter:
                expect(field).to_have_value("Keep this unsent")
                expect(panel.get_by_role("button", name="Ask question")).to_be_enabled()
            else:
                expect(panel.locator(".question").last).to_have_text("Upcoming interviews")
                expect(field).to_have_value("")
            assert len(owner.get(API + "/assistant").json()["turns"]) == count + (1 if alter else 2)
            current.close()
        print("One explicit follow-up only after confirmation. Edits cancel the pending request.")
        parallel_turns(stack, host, apps, [a, b])
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
