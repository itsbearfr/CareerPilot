"""Disposable student calendar with synthetic recruitment notices. No scheduler."""

import argparse
import os
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime

from automation_demo import check
from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from evaluate_automations import fixture, install, integrity
from outreach_smoke import context, isolated

DAY = datetime.fromisoformat("2027-01-11T08:00Z")


def notify(m, n, wording, *, role=None, thread="fixture-thread"):
    from app.opportunities.identity import legacy_key
    from app.repositories.planning import state
    from app.workbench.agenda import receive
    from app.workbench.occurrences import member

    app = m["app"]
    with member(app, m["grant"]), app.state.sessions.begin() as s:
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        key = receive(
            local,
            thread,
            str(n),
            f"2027-01-10T0{n}:00Z",
            wording,
            role=role or legacy_key(app.state.catalog[0]),
            source="Recorded recruiter",
        )
        if local != row.data.get("workbench", {}):
            row.data = {**row.data, "workbench": local}
            row.version += 1
        return key


def get(c):
    r = c.get(API + "/agenda")
    r.raise_for_status()
    return r.json()


def entry(c, key):
    return next(v for v in get(c)["agenda"]["entries"] if v["id"] == key)


def dates(m, b):
    c = m["c"]
    one = "Interview round 1 confirmed 2027-01-11T10:30Z"
    two = "Interview round 1 rescheduled 2027-01-11T20:00Z"
    key = notify(m, 1, one)
    notify(m, 1, one)
    v = entry(c, key)
    assert v["local"] == "2027-01-11 16:00" and v["reminder"] == "2027-01-11 15:00"
    assert get(c)["counts"]["interviews"] == 1
    path = API + "/agenda/" + key + "/event.ics?revision="
    original = c.get(path + "1")
    assert "DTSTART:20270111T103000Z" in original.text
    stale = get(c)["version"]
    assert notify(m, 2, two) == key
    notify(m, 1, one)
    notify(m, 2, two)
    assert (
        c.post(
            API + "/agenda", json=dict(version=stale, id=key, revision=1, action="complete")
        ).status_code
        == 409
    )
    assert get(c)["counts"]["interviews"] == 0 and c.get(API).json()["counts"]["interviews"] == 0
    v = entry(c, key)
    assert (
        v["revision"] == 2
        and v["local"] == "2027-01-12 01:30"
        and v["reminder"] == "2027-01-12 00:30"
    )
    revised = c.get(path + "2")
    assert (
        "DTSTART:20270111T200000Z" in revised.text
        and original.text.split("UID:")[1].splitlines()[0]
        == revised.text.split("UID:")[1].splitlines()[0]
    )
    assert c.get(path + "1").status_code == b["c"].get(path + "2").status_code == 409
    grant = m["grant"]
    grant.accounts.memberships.remove(grant.user)
    try:
        assert c.get(path + "2").status_code == 401
    finally:
        grant.accounts.memberships.add(grant.user)
    ask = notify(m, 3, "Please share availability Friday at 3")
    assert entry(c, ask)["open"] and not entry(c, ask)["at"]
    assert c.get(API + "/agenda/" + ask + "/event.ics?revision=1").status_code == 409
    assert len([x for x in get(c)["agenda"]["entries"] if x["reminder"]]) == 1
    print("Reschedule verified, cross-workspace, stale tab and revocation denied.")
    return key


def display(page, folder, width):
    from playwright.sync_api import expect

    page.goto(ORIGIN + "/v2/#/calendar")
    area = page.locator(".diary")
    expect(area).to_contain_text("2027-01-12 01:30")
    area.get_by_role("button", name="Inbox", exact=True).press("Enter")
    expect(area).to_contain_text("Time unresolved")
    area.get_by_role("button", name="Agenda", exact=True).click()
    with page.expect_download() as dl:
        area.get_by_role("button", name="Export selected ICS").first.click()
    assert b"DTSTART:20270111T200000Z" in dl.value.path().read_bytes()
    dl.value.delete()
    check(page, ".diary", folder, "agenda-" + str(width))
    actions = area.locator(".record-group")
    # Calendar already owns this destination. Returning to Inbox must move focus
    # and expose all outstanding actions even after filtering another view.
    buttons = actions.locator("a, button").evaluate_all(
        "links => links.map(el=>{const {x,y,width,height}=el.getBoundingClientRect();"
        "return {x,y,width,height}})"
    )
    assert buttons and all(item["height"] >= 44 for item in buttons), buttons
    for first, second in zip(buttons, buttons[1:], strict=False):
        assert (
            second["x"] >= first["x"] + first["width"] + 8
            or second["y"] >= first["y"] + first["height"] + 8
        ), buttons
    area.get_by_label("Filter by type").select_option("interview")
    actions.get_by_role("button", name="Review local actions").press("Enter")
    inbox = area.get_by_role("button", name="Inbox", exact=True)
    expect(inbox).to_be_focused()
    expect(inbox).to_have_attribute("aria-pressed", "true")
    expect(area.get_by_label("Filter by type")).to_have_value("")
    expect(area).to_contain_text("Time unresolved")
    area.get_by_role("button", name="Agenda", exact=True).click()


def student(a):
    from studio_cases import inputs

    c = a["c"]
    before = c.get("/api/v2/profile").json()
    facts, notes = inputs()
    items = []
    for fact in facts:
        if fact.kind == "project":
            items.append(
                dict(
                    kind="project",
                    value=fact.value,
                    decision="confirm",
                    contribution=fact.project.contributions,
                    **notes[fact.id],
                )
            )
    r = c.post(
        API + "/studio/library/review", json=dict(expected_version=before["version"], entries=items)
    )
    assert r.is_success, r.status_code


def practice(m, b, key, *, extra_pdf=None):
    from app.opportunities.identity import legacy_key
    from verify_occurrences import ROOT, created, done, event

    c = m["c"]

    def req(c, **kw):
        return c.post(API + "/preparation", json=dict(version=get(c)["version"], **kw))

    assert req(b["c"], event=key).status_code == 409
    ctx = req(c, event=key).json()
    assert not ctx["linked"] and len(ctx["docs"]) == (3 if extra_pdf else 2)
    if extra_pdf:
        assert any(d["sha256"] == extra_pdf and d["version"] == 3 for d in ctx["docs"]), len(
            ctx["docs"]
        )
    assert req(c, event=key, action="generate", stamp=ctx["stamp"]).status_code == 409
    response = req(c, event=key, action="generate", stamp=ctx["stamp"], choice=m["doc"])
    assert response.is_success, response.status_code
    pack = response.json()["pack"]
    assert pack["cv"]["version"] == 2 and "100 held-out" in pack["project"], pack["project"]
    assert req(c, role=ctx["role"]).json()["pack"]["id"] == pack["id"]
    second = legacy_key(m["app"].state.catalog[1])
    ctx2 = req(c, role=second).json()
    other = req(c, role=second, choice="limited", action="generate", stamp=ctx2["stamp"]).json()[
        "pack"
    ]
    assert (
        "PostgreSQL indexes" in other["project"]
        and "local benchmark" in other["project"]
        and not other["cv"]
    )
    templates = c.get(ROOT).json()["templates"]
    rule = templates["Interview preparation"]["rule"]
    saved = created(c, rule)
    payload = event(saved, m["lab"].now)
    response = c.post(ROOT + "/simulate", json=payload)
    assert response.is_success, response.status_code
    job = response.json()
    done(c, job["job"])
    record = next(v for v in c.get(ROOT).json()["runs"] if v["id"] == job["run"])
    assert record["packs"] == [key], (record["info"]["counts"], record["holds"])
    assert c.post(ROOT + "/simulate", json=payload).json()["replay"]
    print("AI and backend, CV choice, limited mode, R9 preparation and replay passed.")
    weekly = created(c, templates["Weekly analytics"]["rule"])
    payload = event(weekly, m["lab"].now)
    job = c.post(ROOT + "/simulate", json=payload).json()
    done(c, job["job"])
    assert c.post(ROOT + "/simulate", json=payload).json()["replay"]
    return job["run"]


def rehearse(page, folder, width):
    from playwright.sync_api import expect

    page.get_by_role("link", name="Prepare for interview", exact=True).first.click()
    pack = page.locator(".pack")
    expect(pack).to_contain_text("100 held-out")
    with page.expect_download() as dl:
        pack.get_by_role("button", name="Inspect CV").click()
    assert dl.value.path().read_bytes().startswith(b"%PDF")
    dl.value.delete()
    pack.get_by_label("Private practice answer").fill(
        "I tested a baseline because it was measurable."
    )
    pack.get_by_role("button", name="Check answer").click()
    expect(pack).to_contain_text("Named personal action · Found")
    pack.get_by_role("button", name="Next question").click()
    expect(pack).to_contain_text("2 of 4")
    check(page, ".pack", folder, "practice-" + str(width))
    pack.get_by_role("link", name="Back to agenda").click()
    print("CV inspected, practice and checklist saved locally.")
    page.goto(ORIGIN + "/v2/#/calendar?report=1")
    report = page.locator(".outcomes")
    expect(report).to_be_visible()
    expect(report).to_contain_text("Simulation")
    report.get_by_role("button", name="First enquiries", exact=True).press("Enter")
    expect(report.locator(".records")).to_contain_text("No supporting records")
    report.get_by_role("button", name="Confirmed interviews", exact=True).click()
    expect(report.locator(".records")).to_contain_text("1 recorded")
    expect(report.locator(".records article a")).to_have_count(1)
    report.get_by_text("Private status", exact=True).click()
    expect(report).to_contain_text("Oldest monitoring check")
    check(page, ".outcomes", folder, "report-" + str(width))


def journey(private, width, args):
    from benchmark_ingestion import evidence_root
    from playwright.sync_api import TimeoutError as Expired
    from playwright.sync_api import expect, sync_playwright

    folder = evidence_root(private, "v2-r11")
    folder.mkdir(exist_ok=True)
    net = []
    from studio_cases import roles

    rows = [*roles(), *fixture()]
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, net, 45511 + i, "agenda" + str(i)))
            for i in range(2)
        ]
        host, (a, b) = install(stack, targets, rows, net)
        doc = a["doc"]
        a["app"].state.agenda_clock = lambda: DAY
        a["app"].state.report_lab = a["lab"]
        before = integrity(a)
        student(a)
        key = dates(a, b)
        rid = practice(a, b, key)
        host, (a, b) = install(stack, targets, rows, net, fresh=False)
        a["doc"] = doc
        a["app"].state.agenda_clock = lambda: DAY
        assert entry(a["c"], key)["local"] == "2027-01-12 01:30"
        a["app"].state.report_lab = a["lab"]
        summaries = [r for r in a["c"].get(API + "/automations").json()["runs"] if "review" in r]
        assert len(summaries) == 1 and summaries[0]["id"] == rid
        review = summaries[0]["review"]
        assert review["unresolved"] >= 1 and review["month"]["counts"]["interviews"] == 1
        assert review["dates"].count("2027-01-12") == 1
        assert b["c"].get(API + "/reports").json()["counts"]["interviews"] == 0
        print("Weekly digest replay, restart and separate workspace passed.")
        if args.rollback:
            os.environ["CAREERPILOT_AGENDA"] = "0"
            assert (
                a["c"].get(API + "/agenda").status_code == 404
                and a["c"].get(API + "/reports").status_code == 404
                and a["c"].get(API + "/insights").is_success
            )
            assert "agenda" not in a["c"].get(API).json()
            os.environ["CAREERPILOT_AGENDA"] = "1"
            assert entry(a["c"], key)["revision"] == 2
            print("Rollback and re-enable passed")
        else:
            pw = stack.enter_context(sync_playwright())
            options = (
                dict(
                    headless=False,
                    executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    args=[
                        "--disable-background-networking",
                        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    ],
                )
                if args.demo
                else {}
            )
            web = pw.chromium.launch(**options)
            stack.callback(web.close)
            with serving(host):
                ctx = context(web, a["token"], width, net)
                page = ctx.new_page()
                page.on("pageerror", lambda _: net.append("script"))
                display(page, folder, width)
                rehearse(page, folder, width)
                if args.demo:
                    try:
                        page.wait_for_event("close", timeout=args.seconds * 1000)
                    except Expired:
                        pass
                else:

                    def switch(route):
                        buffered = route.fetch()
                        assert buffered.status == 200
                        ctx.add_cookies(
                            [
                                dict(
                                    name="cp_local",
                                    value=b["token"],
                                    url=ORIGIN,
                                    httpOnly=True,
                                    sameSite="Strict",
                                )
                            ]
                        )
                        route.fulfill(response=buffered)

                    page.route("**/agenda/*/selection?*", switch, times=1)
                    downloads = []
                    page.on("download", lambda d: downloads.append(d))
                    page.goto(ORIGIN + "/v2/#/calendar")
                    page.locator(".diary").get_by_role(
                        "button", name="Export selected ICS"
                    ).first.click()
                    expect(page.locator("body")).to_contain_text("session expired")
                    assert not downloads and "Round 1" not in page.locator("body").inner_text()
                ctx.close()
            print(width, "keyboard, selected ICS, restart and accessibility passed")
        assert integrity(a) == before
    assert not net
    print("External attempts", len(net))


def main():
    p = argparse.ArgumentParser()
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--rollback", action="store_true")
    p.add_argument("--seconds", type=int, default=600, choices=range(1, 601))
    args = p.parse_args()
    private = initialize()
    os.environ.update(
        CAREERPILOT_AGENDA="1",
        CAREERPILOT_REPORTS="1",
        CAREERPILOT_PREPARATION="1",
        CAREERPILOT_AUTOMATIONS="1",
        CAREERPILOT_LOCAL_JOBS="local",
    )
    for width in [1440] if args.rollback or args.demo else [1440, 390]:
        journey(private, width, args)


if __name__ == "__main__":
    main()
