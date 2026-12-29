"""Connected paging checks using synthetic board rows and an isolated browser."""

import os
import secrets
from contextlib import ExitStack
from datetime import UTC, datetime

from benchmark_ingestion import database, initialize
from board_smoke import (
    API,
    ORIGIN,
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
from verify_occurrences import bind


def main():
    private = initialize()
    os.environ.update(CAREERPILOT_AGENDA="1", CAREERPILOT_REPORTS="1")
    net = []
    offline(net)
    from playwright.sync_api import expect, sync_playwright

    with ExitStack() as stack:
        target = stack.enter_context(database(private, 45649, "pages"))
        provision(target[0])
        token = secrets.token_urlsafe(36)
        tape = Recording()
        tape.rows = [listing(i) for i in range(1, 43)]
        host = host_for([target], [token], [tape])
        c = stack.enter_context(client(host, token))
        assert refresh(c)["status"] == "succeeded"
        snap = read(c)
        assert read(c, "/reports")["counts"]["discoveries"] == 0
        (app,) = host.products.values()
        lab, _ = bind(target, app, token, datetime.now(UTC))
        app.state.report_lab = lab
        assert read(c, "/reports")["counts"]["discoveries"] == 42
        jobs = []
        for n in (1, 2):
            rows = c.post(
                API + "/search",
                json=dict(
                    version=snap["version"],
                    profileVersion=snap["profileVersion"],
                    page=n,
                    text="Python",
                ),
            )
            rows.raise_for_status()
            jobs.extend(rows.json()["items"])
        print("Recorded roles", snap["total"], flush=True)
        assert len(jobs) >= 14
        for job in jobs[:14]:
            c.put(
                API + "/bookmark",
                json=dict(
                    version=snap["version"],
                    profileVersion=snap["profileVersion"],
                    key=job["id"],
                    saved=True,
                ),
            ).raise_for_status()
            snap = read(c)
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        ctx = context(browser, token, 1440, net)
        page = ctx.new_page()
        page.set_default_timeout(15000)
        page.goto(ORIGIN + "/v2/#/discover")
        rank = page.locator(".refine")
        expand = rank.locator(":scope > summary")
        expand.press("Enter")

        def save_view():
            return page.expect_response(
                lambda r: "/views/" in r.url and r.request.method == "PUT" and r.ok
            )

        def click(panel, label):
            panel.get_by_role("button", name=label, exact=True).click()

        cap = rank.get_by_label("Limit per group")
        cap.fill("2")
        click(rank, "Check matches")
        click(rank, "Next group page")
        expect(rank).to_contain_text("page 2")
        draft = rank.get_by_label("Save as")
        with save_view():
            draft.fill("Unfinished ranking")
        with page.expect_request(
            lambda r: r.url.endswith("/ranking") and r.method == "POST"
        ) as sent:
            click(rank, "Previous group page")
        expect(rank).to_contain_text("page 1")
        assert not sent.value.post_data_json.get("save_as"), "paging_requested_save"
        assert not read(c, "/ranking")["saved"]
        page.reload()
        expand.press("Enter")
        expect(draft).to_have_value("Unfinished ranking")
        expect(cap).to_have_value("2")
        with save_view():
            draft.fill("Unfinished again")
        # Leave before running another search. A route change must not imply consent to save.
        page.goto(ORIGIN + "/v2/#/companies")
        page.get_by_label("Company search").wait_for()
        page.goto(ORIGIN + "/v2/#/discover")
        expand.press("Enter")
        expect(draft).to_have_value("Unfinished again")
        assert not read(c, "/ranking")["saved"]
        print("Ranking paging and unsaved name passed", flush=True)

        page.goto(ORIGIN + "/v2/#/saved")
        search = page.get_by_label("Search opportunities", exact=True)
        search.fill("Python")
        pager = page.locator(".pagination")
        expect(pager).to_contain_text("1 / 2")
        with save_view():
            click(pager, "Next")
        expect(pager).to_contain_text("2 / 2")
        page.reload()
        expect(search).to_have_value("Python")
        expect(pager).to_contain_text("2 / 2")
        click(pager, "Previous")
        expect(pager).to_contain_text("1 / 2")
        print("Saved paging passed", flush=True)

        page.goto(ORIGIN + "/v2/#/calendar?report=1")
        report = page.locator(".outcomes")
        expect(report).to_contain_text("Simulation")
        click(report, "Distinct observed roles")
        expect(report.locator(".records article")).to_have_count(30)
        group = report.get_by_label("Group by")
        with save_view():
            group.select_option("company")
        for label, n in [("More records", 2), ("Previous records", 1)]:
            with page.expect_response(lambda r: "/reports/records?" in r.url and r.ok) as detail:
                click(report, label)
            assert "dimension=source" in detail.value.url and f"page={n}" in detail.value.url
            expect(group).to_have_value("company")
        page.reload()
        expect(group).to_have_value("company")
        click(report, "Distinct observed roles")
        expect(report.locator(".records article")).to_have_count(30)
        print("Pending analytics dimension retained without applying during paging", flush=True)
    assert not net


if __name__ == "__main__":
    main()
