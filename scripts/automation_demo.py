"""Single-event student rehearsal on synthetic data. No scheduler or delivery capability."""

import argparse
import os
from contextlib import ExitStack

from benchmark_ingestion import initialize
from board_smoke import ORIGIN, serving
from evaluate_automations import fixture, install, integrity, judge, observe, reviews
from outreach_smoke import context, isolated
from verify_builder import MAIN
from verify_occurrences import DUE, ROOT, done, event, listener, qualify


def check(page, selector, folder, label):
    region = page.locator(selector)
    violations = region.evaluate(
        "async el=>(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])"
    )
    assert not violations, violations
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=folder / (label + ".png"), full_page=True)


def start(page, m, rows, folder, width):
    from playwright.sync_api import expect

    c = m["c"]
    page.goto(ORIGIN + "/v2/")
    box = page.get_by_role("dialog", name="Local assistant")
    page.get_by_label("Search local opportunities", exact=True).fill(MAIN)

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    click("Ask assistant")
    expect(box).to_contain_text("Which drafts")
    field = box.get_by_label("Ask local assistant", exact=True)
    field.fill("Unsent enquiry drafts for review")
    field.press("Enter")
    expect(box.locator(".line").last).to_contain_text("up to 5 unsent enquiries")
    box.get_by_role("link", name="Open Automations").last.click()
    region = page.locator(".automations")
    expect(region).to_contain_text("at least ₹25,000/month")
    click("Preview rule")
    expect(region).to_contain_text("selected · 5")
    for day in ("08", "11", "12"):
        expect(region).to_contain_text("2027-01-" + day + " 08:00")
    expect(region).to_contain_text("excluded · 3")
    click("Save inactive")
    expect(region).to_contain_text("v1 · inactive")
    saved = c.get(ROOT).json()["rules"][0]
    with listener(m["app"], m["grant"]) as post:
        post(event(saved), 409)
        qualify(m["app"], m["grant"], saved)
        m["lab"].now = DUE
        accepted = post(event(saved))
        done(c, accepted["job"])
        duplicate = post(event(saved))
        assert duplicate["replay"] and accepted["run"] == duplicate["run"]
    click("Refresh runs")
    expect(region).to_contain_text("draft · done")
    expect(region).to_contain_text("5 selected")
    expect(page.get_by_role("region", name="Local jobs")).to_contain_text(
        "Automation rehearsal · done"
    )
    region.get_by_role("button", name="Local jobs ·", exact=False).click()
    check(page, ".automations", folder, f"run-{width}")
    rid = accepted["run"]
    judge(observe(c, rid, rows, False))
    region.get_by_role("link", name="Open in Outreach · 5").click()
    expect(page.locator(".rehearsals")).to_contain_text("Example silver")
    check(page, ".rehearsals", folder, f"outreach-{width}")
    return rid


def inspect(page, c, rid):
    from playwright.sync_api import expect

    before = reviews(c, rid)
    editor = page.get_by_label("Review body", exact=True)
    editor.fill(before[0]["body"] + "\nThank you.")
    page.get_by_role("button", name="Save review edit").click()
    expect(page.locator(".rehearsals")).to_contain_text("Saved in this simulation only.")
    after = reviews(c, rid)
    assert len(after) == 5 and after[0]["revision"] == 2 and after[1:] == before[1:]
    out = c.post(
        ROOT + "/runs/" + rid + "/reviews",
        json=dict(
            key=before[0]["key"], revision=1, subject=before[0]["subject"], body=before[0]["body"]
        ),
    )
    assert out.status_code == 409
    assert reviews(c, rid) == after


def reopened(web, net, members, width, rid):
    from playwright.sync_api import expect

    a, b = members
    ctx = context(web, a["token"], width, net)
    page = ctx.new_page()
    page.goto(ORIGIN + "/v2/#/outreach?trial=" + rid)
    expect(page.locator(".rehearsals")).to_contain_text("Example silver · v2")

    def switch(route):
        buffered = route.fetch()
        assert buffered.status == 200
        ctx.add_cookies(
            [dict(name="cp_local", value=b["token"], url=ORIGIN, httpOnly=True, sameSite="Strict")]
        )
        route.fulfill(response=buffered)

    page.route(ORIGIN + ROOT + "/runs/" + rid + "/reviews", switch, times=1)
    page.reload()
    expect(page.locator("body")).to_contain_text("session expired")
    expect(page.locator("body")).not_to_contain_text("Example silver")
    ctx.close()
    os.environ["CAREERPILOT_AUTOMATIONS"] = "0"
    try:
        c = a["c"]
        assert c.get(ROOT).status_code == 404
        assert c.get(ROOT + "/runs/" + rid + "/reviews").status_code == 404
        assert c.get(ROOT.replace("automations", "rules")).is_success
        assert c.get(ROOT.replace("automations", "outreach")).is_success
        ctx = context(web, a["token"], width, net)
        page = ctx.new_page()
        page.goto(ORIGIN + "/v2/#/automations")
        expect(page.locator(".automations [role=alert]")).to_be_visible()
        expect(page.locator(".automations")).not_to_contain_text("Example silver")
        ctx.close()
    finally:
        os.environ["CAREERPILOT_AUTOMATIONS"] = "1"


def journey(private, width, interactive, seconds, rollback):
    from playwright.sync_api import TimeoutError as WaitExpired
    from playwright.sync_api import sync_playwright

    net = []
    from benchmark_ingestion import evidence_root

    folder = evidence_root(private, "v2-r10")
    folder.mkdir(exist_ok=True)
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, net, 45476 + i, "demoauto" + str(i)))
            for i in range(2)
        ]
        rows = fixture()
        host, members = install(stack, targets, rows, net)
        a, b = members
        before = integrity(a)
        if rollback:
            os.environ["CAREERPILOT_AUTOMATIONS"] = "0"
            c = a["c"]
            assert c.get(ROOT).status_code == 404
            assert c.get(ROOT.replace("automations", "rules")).is_success
            assert c.get(ROOT.replace("automations", "outreach")).is_success
            assert before == integrity(a) and not net
            print("Rollback by process flag verified. Manual rules and Outreach available.")
            return
        pw = stack.enter_context(sync_playwright())
        options = {}
        if interactive:
            options = dict(
                headless=False,
                executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                args=[
                    "--disable-background-networking",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
        web = pw.chromium.launch(**options)
        stack.callback(web.close)
        with serving(host):
            ctx = context(web, a["token"], width, net)
            page = ctx.new_page()
            page.on("pageerror", lambda _: net.append("script"))
            rid = start(page, a, rows, folder, width)
            if interactive:
                print(
                    "Five synthetic drafts ready. Return to Automations for Local jobs."
                    " Close the tab to discard.",
                    flush=True,
                )
                try:
                    page.wait_for_event("close", timeout=seconds * 1000)
                except WaitExpired:
                    pass
            else:
                inspect(page, a["c"], rid)
            ctx.close()
        assert before == integrity(a)
        if not interactive:
            restarted, others = install(stack, targets, rows, net, fresh=False)
            with serving(restarted):
                reopened(web, net, others, width, rid)
            assert before == integrity(a)
            print(
                width,
                "assistant, editor, HTTP, job, edits, axe, restart, switch and rollback passed.",
            )
    assert not net
    print("External attempts", len(net))


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--rollback", action="store_true")
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 600:
        parser.error("Use 1 to 600 seconds")
    private = initialize()
    os.environ["CAREERPILOT_AUTOMATIONS"] = "1"
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "local"
    for width in (1440,) if args.demo or args.rollback else (1440, 390):
        journey(private, width, args.demo, args.seconds, args.rollback)


if __name__ == "__main__":
    main()
