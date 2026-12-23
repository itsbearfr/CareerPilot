"""Exercise the preview and explicit local write through the production Vue bundle."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from outreach_smoke import context
from student_identity import flags, grant, host_for, login, offline, space

HEADER = "company,title,application_url,amount,currency,period,graduates,work_mode"
ROW = 'Campus Lab,"Python, backend intern",https://campus.invalid/role,25000,INR,month,2028,remote'


def main():
    private = initialize()
    flags()
    net = []
    offline(net)
    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import expect, sync_playwright

    folder = Path(mkdtemp(prefix="review-csv-", dir=private))
    print("Synthetic images", folder.name, flush=True)
    with ExitStack() as stack:
        targets = [stack.enter_context(space(private, i)) for i in range(2)]
        host, _ = host_for(targets, [], FixtureIssuer())
        users = []
        for i, target in enumerate(targets):
            name = "Student" + str(i)
            grant(target, name)
            users.append(login(stack, host, name, target[1]))
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        for i, width in enumerate([1440, 390]):
            c = users[i]
            ctx = context(browser, c.cookies.get("cp_local"), width, net)
            page = ctx.new_page()
            page.goto(ORIGIN + "/v2/#/companies")
            page.get_by_text("Watchlist and source review", exact=False).first.click()
            page.get_by_text("Import listings from CSV", exact=True).press("Enter")
            area = page.locator(".csv-import")
            box = area.get_by_label("CSV text")
            preview = area.get_by_role("button", name="Preview CSV")
            confirm = area.get_by_role("button", name="Confirm CSV import")
            await_text = area.get_by_role("status")

            def history(c=c):
                return c.get(API + "/sources").json()["notices"]

            assert not history()
            await_text.wait_for(state="attached")
            box.fill(HEADER + "\ninvalid")
            preview.press("Enter")
            expect(area.get_by_role("alert")).to_contain_text("Nothing imported")
            assert not history()
            area.get_by_label("Choose CSV").set_input_files(
                dict(name="campus.csv", mimeType="text/csv", buffer=(HEADER + "\n" + ROW).encode())
            )
            expect(box).to_have_value(HEADER + "\n" + ROW)
            preview.press("Enter")
            expect(confirm).to_be_visible()
            area.get_by_role("button", name="Cancel review").click()
            expect(box).to_have_value(HEADER + "\n" + ROW)
            assert not history()
            preview.click()
            expect(confirm).to_be_visible()
            expect(area).to_contain_text("25000 INR / month")
            expect(area).to_contain_text("remote")
            assert not area.evaluate("async el=>(await axe.run(el)).violations.map(v=>v.id)")
            for zoom in [1, 1.25, 1.5, 2] if i == 0 else [1]:
                page.evaluate("z=>document.documentElement.style.zoom=z", zoom)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), (
                    width,
                    zoom,
                )
            page.evaluate("document.documentElement.style.zoom=1")
            area.screenshot(path=folder / f"preview-{width}.png")
            confirm.press("Enter")
            expect(await_text).to_contain_text("Reviewed CSV recorded")
            assert len(history()) == 1
            box.fill(HEADER + "\n" + ROW)
            preview.click()
            expect(area).to_contain_text("Possible duplicate")
            confirm.click()
            expect(await_text).to_contain_text("Reviewed CSV recorded")
            assert len(history()) == 1
            ctx.close()
            print(
                width,
                "review, invalid input, manual confirm, replay, scoped axe passed",
                flush=True,
            )
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
