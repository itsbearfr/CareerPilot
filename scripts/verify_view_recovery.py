"""Browser verification for private reload recovery and read-only grant visibility."""

import secrets
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from benchmark_ingestion import database, initialize
from board_smoke import (
    API,
    ORIGIN,
    Recording,
    client,
    host_for,
    listing,
    provision,
    refresh,
    serving,
)
from outreach_smoke import context
from student_identity import offline


def main():
    private = initialize()
    net = []
    offline(net)
    from app.profiles.connections import GrantInfo
    from playwright.sync_api import expect, sync_playwright

    with ExitStack() as stack:
        target = stack.enter_context(database(private, 45647, "reload"))
        provision(target[0])
        token = secrets.token_urlsafe(36)
        tape = Recording()
        tape.rows = [listing(i) for i in range(1, 16)]
        host = host_for([target], [token], [tape])
        ((owner, app),) = host.products.items()
        grants = {}
        app.state.connection_status = lambda k: grants if k == owner else {}
        c = stack.enter_context(client(host, token))
        assert refresh(c)["status"] == "succeeded"
        tab = API + "/views/" + str(uuid4())
        payload = dict(sequence=3, data={"companies": "private"})
        assert c.put(tab, json=payload).json() == {"saved": True}
        assert c.put(tab, json=dict(sequence=2, data={})).json() == {"saved": False}
        assert c.get(tab).json() == payload
        assert c.put(tab, json=dict(sequence=5, data={"commands": "private"})).status_code == 422
        # Same membership with a rotated session cannot recover the old tab.
        auth = host.accounts.resolve
        second = secrets.token_urlsafe(36)
        host.accounts.resolve = lambda value: auth(token) if value == second else auth(value)
        other = stack.enter_context(client(host, second))
        assert other.get(tab).json() is None
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        ctx = context(browser, token, 1440, net)
        page = ctx.new_page()
        page.goto(ORIGIN + "/v2/#/discover")
        field = page.get_by_label("Search opportunities", exact=True)
        field.fill("Python")
        next_page = page.locator(".pagination").get_by_role("button", name="Next", exact=True)
        expect(next_page).to_be_enabled(timeout=15000)
        page.get_by_text("Saved searches ·", exact=False).first.press("Enter")
        name = page.get_by_label("Search name", exact=True)
        name.fill("Synthetic unfinished edit")
        with page.expect_response(
            lambda r: "/views/" in r.url and r.request.method == "PUT" and r.ok
        ):
            next_page.press("Enter")
        expect(page.locator(".pagination")).to_contain_text("2 / 2")
        page.reload()
        expect(field).to_have_value("Python")
        expect(page.locator(".pagination")).to_contain_text("2 / 2")
        expect(name).to_have_value("Synthetic unfinished edit")
        page.goto(ORIGIN + "/v2/#/companies")
        company = page.get_by_label("Company search")
        with page.expect_response(
            lambda r: "/views/" in r.url and r.request.method == "PUT" and r.ok
        ):
            company.fill("Company canary")
        page.reload()
        expect(company).to_have_value("Company canary")
        storage = page.evaluate("JSON.stringify([sessionStorage,localStorage,location.href])")
        assert all(
            k not in storage for k in ["Company canary", "Synthetic unfinished edit", "Python"]
        )
        page.goto(ORIGIN + "/v2/#/settings")
        panel = page.locator('dl[aria-label="Integration permissions"]')
        expect(panel.get_by_text("Disconnected", exact=True)).to_have_count(4)
        button = page.get_by_role("button", name="Refresh permissions")
        scopes = frozenset({"https://www.googleapis.com/auth/gmail.readonly"})
        for minutes, label in [(10, "Grant current"), (-1, "Expired")]:
            grants["gmail_read"] = GrantInfo(
                owner, scopes, datetime.now(UTC) + timedelta(minutes=minutes)
            )
            button.press("Enter")
            expect(panel).to_contain_text(label)
        grants.clear()
        button.press("Enter")
        expect(panel.get_by_text("Disconnected", exact=True)).to_have_count(4)
        host.accounts.memberships.clear()
        assert c.get(tab).status_code == 401
        assert other.get("/api/v2/readiness").status_code == 401
        print(
            "Pagination, search and directory reload, "
            "prior-session denial, grant expiry and disconnect passed."
        )
    assert not net


if __name__ == "__main__":
    main()
