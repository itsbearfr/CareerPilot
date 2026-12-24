"""Exercise a reversible policy review using keyboard controls on a disposable host."""

from contextlib import ExitStack

from benchmark_ingestion import evidence_root, initialize
from board_smoke import serving
from evaluate_outreach import boot, check
from outreach_smoke import (
    candidate,
    context,
    employer,
    fixture_sessions,
    isolated,
    jobs,
    journey,
    read,
    screens,
)


def main():
    from playwright.sync_api import expect, sync_playwright

    private = initialize()
    net = []
    folder = evidence_root(private, "v2-review") / "policy"
    folder.mkdir(parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (1440, 390):
            rows = jobs()
            with isolated(private, net, port=45494) as target, ExitStack() as stack:
                c, app, host, token = boot(stack, target, rows, net)
                docs = candidate(c, app)
                with fixture_sessions(app).begin() as s:
                    employer(s, rows[0], "monthly")
                stack.enter_context(serving(host))
                ctx = context(browser, token, width, net)
                stack.callback(ctx.close)
                page = ctx.new_page()
                journey(page, rows, width, folder, target[0])
                area = page.locator(".outreach")
                area.get_by_text("Propose a new scope or follow-up policy").press("Enter")
                area.get_by_label("Proposed follow-up calendar").select_option("all_days")
                area.get_by_role("button", name="Revalidate", exact=True).press("Enter")
                expect(area).to_contain_text("All days · Proposal only")
                area.get_by_role("button", name="Save revision").press("Enter")
                expect(area).to_contain_text("review · v2")
                area.get_by_role("button", name="Pause review").press("Enter")
                expect(area).to_contain_text("paused · v3")
                assert read(c)["counts"]["drafts"] == 0
                area.get_by_role("button", name="Withdraw", exact=True).press("Enter")
                expect(area).to_contain_text("All days · Withdrawn")
                page.reload()
                expect(area).to_contain_text("withdrawn · v4")
                area.get_by_text("Review history", exact=True).press("Enter")
                expect(area).to_contain_text("v2 · pause")
                expect(area).to_contain_text(docs[1]["document_id"])
                (saved,) = read(c, "/outreach")["items"]
                assert saved["permission"] == "none" and saved["status"] == "withdrawn"
                assert [r["action"] for r in saved["history"]] == ["save", "pause", "withdraw"]
                check(app, 0)
                screens(width, "withdrawn", page, folder)
                assert not net
                print(width, "withdrawn after reload. Zero attempts and charges.", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
