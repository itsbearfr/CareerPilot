"""One synthetic history across student sign-in, Studio, recorded reply and recovery."""

import time
from base64 import urlsafe_b64decode
from contextlib import ExitStack
from datetime import timedelta
from hashlib import sha256

from benchmark_ingestion import evidence_root, initialize
from board_smoke import ORIGIN, read, serving
from evaluate_automations import fixture
from evaluate_outreach import SIM, check, create, decision, exact, payload
from outreach_smoke import NOW, context, fixture_sessions, jobs
from rehearse_student import journey, transfer
from student_identity import flags, grant, host_for, login, offline, space
from student_journey import DAY, get

PERIOD = "/reports?start=2026-12-01&end=2027-01-15"


def simulation(target, app):
    from app.dashboard.ownership import namespace
    from app.workbench.mail_review import History
    from app.workbench.simulation import Recording, Rehearsal, prepare_fixture

    engine, principal, folder = target
    lab = Rehearsal(engine, namespace(principal), folder, NOW, Recording(engine))
    lab.history = History(lab.sender, lab.owner)
    prepare_fixture(lab)
    app.state.report_lab = app.state.outreach_rehearsal = lab
    app.state.agenda_clock = lambda: DAY
    return lab


def verify_receipts(c, app, key, doc):
    from app.models import CommunicationNotification, IncomingCommunication
    from sqlalchemy import select

    check(app, 1)
    with fixture_sessions(app)() as s:
        messages = s.scalars(select(IncomingCommunication)).all()
        notices = s.scalars(select(CommunicationNotification)).all()
        assert len(messages) == len(notices) == 1
        assert notices[0].payload["message_id"] == messages[0].message_id
    saved = next(x for x in read(c, "/outreach")["items"] if x["key"] == key)
    assert saved["delivery"] == "unknown" and saved["status"] == "accepted"
    assert saved["attachment"]["version"] == 2 and saved["attachment"]["sha256"] == doc
    assert len(saved["timeline"]["events"]) == 1
    assert saved["timeline"]["decision"] == "Follow-up stopped"
    assert len(read(c, "/assistant")["turns"]) == 2
    r = read(c, PERIOD)
    assert r["simulation"]
    counts = r["counts"]
    assert counts["originals"] == counts["accepted"] == 1
    assert counts["submissions"] == counts["followups"] == 0
    assert counts["human"] == counts["threads"] == 1
    assert any(e["local"] == "2027-01-12 01:30" for e in get(c)["agenda"]["entries"])
    assert (
        sha256(c.get("/api/product/assistant/download/" + doc + "/original").content).hexdigest()
        == doc
    )
    return counts


def follow(stack, target, host, app, page, width, screens, job):
    from playwright.sync_api import expect

    c = login(stack, host, "student0" if width == 1440 else "student1", target[1])
    lab = simulation(target, app)
    app.state.catalog.append(job)
    resumes = c.get("/api/v2/profile").json()["resumes"]
    doc = next(r["document_id"] for r in resumes if r["version"] == 2)
    assert len(read(c, "/studio/export")["versions"]) >= 1
    draft = create(c, app, job, doc)
    assert draft["attachment"]["version"] == 2
    assert c.post(SIM, json=payload(c, draft, "simulate")).status_code == 409
    approved = decision(c, draft, "approve")
    check(app, 0)
    click = payload(c, approved, "simulate")
    result = c.post(SIM, json=click).json()
    assert result["status"] == "accepted"
    assert c.post(SIM, json=click).json()["operationId"] == result["operationId"]
    recorded = lab.transport.observed(result["operationId"])
    raw = urlsafe_b64decode(recorded["resource"]["raw"])
    pdf = c.get("/api/product/assistant/download/" + doc + "/original").content
    exact(raw, draft, pdf)
    key = draft["key"]
    page.goto(ORIGIN + "/v2/#/outreach?key=" + key)
    area = page.locator(".outreach")
    area.get_by_role("button", name="Add fictional recruiter reply").press("Enter")
    expect(area).to_contain_text("Follow-up stopped")
    with page.expect_response(lambda r: r.url.endswith("/outreach/monitor")) as response:
        area.get_by_role("button", name="Replay fictional reply").click()
    assert response.value.ok
    counts = verify_receipts(c, app, key, doc)
    assert len(lab.transport.calls) == 1
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=screens / f"reply-{width}.png", full_page=True)
    print(
        width,
        "simulated acceptance, v2, one charge, reply and notice, no delivery or application",
        flush=True,
    )
    return key, doc, counts


def run(private, screens, width, net):
    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import sync_playwright
    from studio_cases import roles

    with ExitStack() as outer:
        targets = [
            outer.enter_context(space(private, index, interrupt=index == 0)) for index in range(2)
        ]
        for index, t in enumerate(targets):
            grant(t, "student" + str(index))
        i = int(width == 390)
        target = targets[i]
        rows = [*roles(), *fixture()]
        extra = jobs()[0]
        with ExitStack() as stack:
            host, apps = host_for(targets, rows, FixtureIssuer(time.monotonic))
            stack.enter_context(serving(host))
            pw = stack.enter_context(sync_playwright())
            web = pw.chromium.launch(
                headless=True,
                args=[
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-sync",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            stack.callback(web.close)
            ctx = context(web, "unused", width, net)
            ctx.clear_cookies()
            ctx.add_cookies(
                [
                    dict(
                        name="cp_fixture",
                        value=host.accounts.issuer.issue(
                            "student0" if width == 1440 else "student1"
                        ),
                        url=ORIGIN,
                        httpOnly=True,
                        sameSite="Strict",
                    )
                ]
            )
            page = ctx.new_page()
            page.set_default_timeout(12000)
            page.goto(ORIGIN + "/student")
            other = login(stack, host, "student" + str(1 - i), targets[1 - i][1])
            held, actor = journey(
                stack, target, apps[i], host, ctx, page, width, dict(c=other), screens
            )
            key, doc, counts = follow(stack, target, host, apps[i], page, width, screens, extra)
            assert not read(other, "/outreach")["items"]
            ctx.close()
        transfer(target, private, held, actor)
        target[0].dispose()
        with ExitStack() as stack:
            host, apps = host_for(
                targets, [*roles(), *fixture(), extra], FixtureIssuer(time.monotonic)
            )
            c = login(stack, host, "student0" if width == 1440 else "student1", target[1])
            lab = simulation(target, apps[i])
            for day in [4, 9]:
                lab.now = NOW + timedelta(days=day)
                assert verify_receipts(c, apps[i], key, doc) == counts
            assert not lab.transport.calls and read(c, "/health")["held"] >= 1
            apps[i].state.report_lab = None
            assert read(c, PERIOD)["counts"]["originals"] == 0
            print(
                width,
                "new application, day 4 and 9 stopped, no dispatch, synthetic exclusion passed",
                flush=True,
            )
    assert all(not t[2].exists() for t in targets)
    assert not net


def main():
    private = initialize()
    net = []
    offline(net)
    flags()
    root = evidence_root(private, "v2-completion")
    assert root.resolve().parent == private
    for width in (1440, 390):
        screens = root / ("joined-" + str(width))
        screens.mkdir(parents=True)
        run(private, screens, width, net)
    print("Both connected runs removed, outside attempts", len(net))


if __name__ == "__main__":
    main()
