"""Three open authenticated pages sharing one recorded board revision."""

import secrets
from contextlib import ExitStack

from benchmark_ingestion import database, initialize
from board_smoke import (
    API,
    ORIGIN,
    TITLE,
    Recording,
    client,
    host_for,
    listing,
    provision,
    read,
    refresh,
    serving,
)
from outreach_smoke import context
from student_identity import offline


def main():
    private = initialize()
    net = []
    offline(net)
    from playwright.sync_api import expect, sync_playwright

    with ExitStack() as stack:
        target = stack.enter_context(database(private, 45644, "tabs"))
        provision(target[0])
        tape = Recording()
        token = secrets.token_urlsafe(36)
        host = host_for([target], [token], [tape])
        c = stack.enter_context(client(host, token))
        assert refresh(c)["status"] == "succeeded"
        first = read(c)
        key = first["roles"][0]["id"]
        response = c.put(
            API + "/bookmark",
            json=dict(
                version=first["version"],
                profileVersion=first["profileVersion"],
                key=key,
                saved=True,
            ),
        )
        response.raise_for_status()
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        ctx = context(browser, token, 1440, net)
        pages = [ctx.new_page() for _ in range(3)]
        active, saved, chat = pages
        for page, route in zip(pages, ("discover", "saved", "discover"), strict=True):
            page.goto(ORIGIN + "/v2/#/" + route)
            expect(page.locator("main")).to_contain_text(TITLE + " 1")
        field = active.get_by_label("Search opportunities", exact=True)
        field.fill("Python")
        chat.keyboard.press("Alt+j")
        question = chat.get_by_label("Ask local assistant", exact=True)
        question.fill("Find Python internships")
        question.press("Enter")
        discussion = chat.get_by_label("Messages", exact=True)
        expect(discussion).to_contain_text(TITLE + " 1")
        question.fill("Unsaved follow-up question")
        prior = read(c)
        tape.clock += 180
        changed = "Python Platform Internship"
        tape.rows = [dict(listing(1), title=changed)]
        active.locator(".board-panel > summary").press("Enter")
        button = active.get_by_role("button", name="Refresh now", exact=True)
        expect(button).to_be_enabled()
        button.press("Enter")
        for page in (active, saved):
            expect(page.locator("main")).to_contain_text(changed, timeout=8000)
        expect(discussion).to_contain_text("Listing updated")
        expect(discussion).to_contain_text(changed)
        expect(discussion).to_contain_text(TITLE + " 1")
        expect(question).to_have_value("Unsaved follow-up question")
        expect(field).to_have_value("Python")
        for scope in ("active", "saved"):
            stale = c.post(
                API + "/search",
                json=dict(
                    version=prior["version"],
                    profileVersion=prior["profileVersion"],
                    scope=scope,
                    text="Python",
                ),
            )
            assert stale.status_code == 409
        (turn,) = read(c, "/assistant")["turns"]
        assert turn["roleKeys"] == [key] and turn["updates"] == [dict(key=key, title=changed)]
        assert len(tape.calls) == 4
        host.accounts.memberships.remove(target[1])
        saved.bring_to_front()
        saved.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(saved.locator("body")).not_to_contain_text(changed)
        assert c.get(API + "/assistant").status_code == 401
        print("Three pages updated, edits retained and revoked access denied.")
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
