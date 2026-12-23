"""Independent January arithmetic using only synthetic R7 recording and R10 fixtures."""

import os
from contextlib import ExitStack
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from benchmark_ingestion import initialize
from board_smoke import API
from outreach_smoke import candidate, employer, fixture_sessions, isolated, post
from verify_occurrences import ROOT, created, done, event

START = datetime.fromisoformat("2027-01-04T04:30Z")
CLOSE = datetime.fromisoformat("2027-01-31T18:29:59Z")
QUESTION = "Which applications and enquiries actually led to replies or interviews this month?"


def seed(stack, private, net):
    import outreach_cases
    from app.campaigns import followups
    from app.opportunities.identity import legacy_key
    from app.workbench.mail_review import consume, fixture_message
    from app.workbench.samples import listing
    from evaluate_outreach import boot, decision

    target = stack.enter_context(isolated(private, net, 45514, "report"))
    rows = [
        listing(
            "case" + letter, route="email", accepts_enquiries=True, observed_at=START.isoformat()
        )
        for letter in "abcde"
    ]
    with patch("outreach_smoke.NOW", START):
        c, app, host, token = boot(stack, target, rows, net)
    demo = app.state.outreach_rehearsal
    sessions = fixture_sessions(app)
    candidate(c, app)
    demo.followup_policy = followups.ACCEPTANCE_POLICY
    items = []
    for job in rows:
        with sessions.begin() as s:
            employer(s, job, job["external_id"], START)
        args = dict(key=legacy_key(job), document=None)
        draft = post(c, **args)
        assert not draft["holds"], draft["holds"]
        saved = post(c, **args, action="save", binding=draft["binding"], operation=str(uuid4()))
        approved = decision(c, saved, "approve")
        item = decision(c, approved, "simulate")
        assert item["accepted"], item["status"]
        items.append(item)
    print("Five original recordings", flush=True)
    with patch.object(outreach_cases, "NOW", START):
        outreach_cases.exercise(sessions, demo, items[4], demo.followup_policy)
    demo.now = CLOSE
    for n, (text, hours) in enumerate(
        [
            ("Your interview is confirmed for 2027-01-11T10:30Z", 6),
            ("We are interested in your application.", 18),
            ("Automatic reply. Out of office", 2),
            ("Delivery failed. Address not found.", 3),
        ]
    ):
        op = items[n]["operationId"]
        parent = outreach_cases.observed(sessions, op)
        message = fixture_message(parent, text, detached=n == 3)
        message["resource"]["internalDate"] = str(
            int((START + timedelta(hours=hours)).timestamp() * 1000)
        )
        demo.history.pages[op] = [(0, 1, [message, message], False)]
    for item in items:
        consume(sessions, demo, item["key"])
    assert len(demo.transport.calls) == 7
    from app.models import IncomingCommunication

    with sessions.begin() as s:
        s.add(
            IncomingCommunication(
                id="unrelated",
                account=demo.sender,
                message_id="unrelated",
                thread_id="other",
                original={},
                classification=dict(category="interest", human=True),
                received_at=START,
            )
        )
    print("Recorded two followups, four inbound events, replay and unrelated message", flush=True)
    return target, rows


def expect(r):
    c = r["counts"]
    assert [
        c[k]
        for k in (
            "originals",
            "followups",
            "accepted",
            "threads",
            "human",
            "bounces",
            "interviews",
            "submissions",
        )
    ] == [5, 2, 7, 2, 2, 1, 1, 0], c
    assert r["cohort"]["rate"] == 2 / 5 and r["cohort"]["medianHours"] == 12, r["cohort"]
    assert r["cohort"]["hours"] == [6, 18]
    assert r["cohort"]["interviews"] == 1 and r["cohort"]["pending"] == 2


def controls(r):
    from copy import deepcopy

    for name in ("human", "threads", "accepted", "interviews", "originals", "clock"):
        wrong = deepcopy(r)
        if name == "clock":
            wrong["cohort"]["medianHours"] = 3
        else:
            wrong["counts"][name] += 1
        try:
            expect(wrong)
        except AssertionError:
            continue
        raise AssertionError(name)


def read(c, path):
    result = c.get(API + path)
    result.raise_for_status()
    return result.json()


def application_control(m, job):
    """Read a separate, labelled snapshot of an assisted history. No submission API."""
    from copy import deepcopy

    from app.models import Application, ApplicationHistory
    from app.opportunities.identity import legacy_key
    from app.repositories.planning import state
    from app.workbench.agenda import receive
    from app.workbench.occurrences import member

    app = m["app"]
    c = m["c"]
    app.state.agenda_clock = lambda: CLOSE
    with member(app, m["grant"]), app.state.sessions.begin() as s:
        key = legacy_key(job)
        snapshot = Application(
            id="sample",
            candidate_ref="recording",
            campaign_ref="private",
            job_key=key,
            company=job["company"],
            title=job["title"],
            application_url="https://example.invalid/snapshot",
            url_hash="a" * 64,
            mode="assisted",
            owner="manual",
            status="offer",
            version=3,
            package=dict(
                kind="real_opportunity_local_preparation",
                package_hash="b" * 64,
                resume=dict(version=2),
            ),
            blockers=[],
            next_action="review",
            created_at=START,
            updated_at=START + timedelta(days=2),
            submitted_at=START,
        )
        s.add(snapshot)
        s.flush()
        prior = "approved"
        for i, stage in enumerate(["submitted", "interview", "offer"]):
            s.add(
                ApplicationHistory(
                    event_id="record-" + str(i),
                    application_id=snapshot.id,
                    fingerprint=str(i) * 64,
                    actor="manual",
                    action="assisted_report" if i == 0 else "record",
                    from_status=prior,
                    to_status=stage,
                    version=i + 1,
                    occurred_at=START + timedelta(days=i),
                    result=dict(details=dict(simulated=True), external_action=False),
                )
            )
            prior = stage
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        receive(
            local,
            "application-thread",
            "notice",
            START.isoformat(),
            "Interview round 1 confirmed 2027-01-11T10:30Z",
            role=key,
            application=snapshot.id,
            source="Recorded recruiter",
        )
        row.data = {**row.data, "workbench": local}
        row.version += 1
    assert read(c, "/reports")["counts"]["submissions"] == 0
    app.state.report_lab = m["lab"]
    detail = read(c, "/reports/records?metric=submissions&dimension=resume")
    assert detail["applications"] == dict(submitted=1, interviews=1, offers=1), detail[
        "applications"
    ]
    assert detail["counts"]["originals"] == 0 and detail["groups"] == {"2": 1}
    assert sorted(r["kind"] for r in detail["items"][0]["outcomes"]) == ["interviews", "offers"]
    print("Separate recorded application, three history rows, one interview and offer verified.")


def stale_browser(host, m, other, private, net):
    from automation_demo import check
    from benchmark_ingestion import evidence_root
    from board_smoke import ORIGIN, serving
    from outreach_smoke import context
    from playwright.sync_api import expect, sync_playwright

    folder = evidence_root(private, "v2-r11")
    folder.mkdir(exist_ok=True)
    with serving(host), sync_playwright() as pw:
        web = pw.chromium.launch()
        try:
            for width in (1440, 390):
                ctx = context(web, m["token"], width, net)
                page = ctx.new_page()
                page.on("pageerror", lambda _: net.append("script"))
                page.goto(ORIGIN + "/v2/#/calendar?report=1")
                report = page.locator(".outcomes")
                expect(report).to_contain_text("Monitoring · stale")
                report.get_by_label("From", exact=True).fill("2027-01-01")
                report.get_by_label("Until (exclusive)", exact=True).fill("2027-02-01")
                report.get_by_role("button", name="Review records", exact=True).click()
                expect(report.locator(".records")).to_contain_text("5 recorded")
                expect(report).to_contain_text("Rate not available")
                expect(report.locator(".records article")).to_have_count(5)
                check(page, ".outcomes", folder, "stale-" + str(width))

                def switch(route, _request, ctx=ctx):
                    old = route.fetch()
                    assert old.status == 200
                    assert "no-store" in old.headers.get("cache-control", "")
                    ctx.add_cookies(
                        [
                            dict(
                                name="cp_local",
                                value=other["token"],
                                url=ORIGIN,
                                httpOnly=True,
                                sameSite="Strict",
                            )
                        ]
                    )
                    route.fulfill(response=old)

                page.route("**/reports/records?*", switch, times=1)
                report.get_by_role("button", name="Human messages", exact=True).click()
                expect(page.locator("body")).to_contain_text("session expired")
                assert not page.locator(".records").count()
                ctx.close()
        finally:
            web.close()
    print("Stale coverage, date filters, no-store, late report and account switch passed.")


def verify(private):
    from evaluate_automations import fixture, install, plan, record, reviews, seed_history
    from verify_occurrences import DUE

    net = []
    with ExitStack() as stack:
        target, rows = seed(stack, private, net)
        # A fresh host cannot execute R7 approvals. It can only read the recording.
        second = stack.enter_context(isolated(private, net, 45515, "separate"))
        jobs = fixture()
        seed_history(target, jobs)
        host, (m, b) = install(stack, [target, second], jobs, net, fresh=False)
        app = m["app"]
        c = m["c"]
        app.state.agenda_clock = lambda: CLOSE
        app.state.report_lab = m["lab"]
        r = read(c, "/reports")
        print(r["counts"], r["cohort"], r["coverage"], flush=True)
        expect(r)
        controls(r)
        assert read(b["c"], "/reports")["counts"]["originals"] == 0
        before = read(c, "")
        expect(before["report"])
        q = c.post(
            API + "/assistant",
            json=dict(
                thread="legacy",
                version=before["version"],
                profileVersion=before["profileVersion"],
                text=QUESTION,
                operation=str(uuid4()),
            ),
        )
        q.raise_for_status()
        text = read(c, "/assistant")["turns"][-1]["text"]
        assert "2 / 5" in text and "40.0%" in text and "12.0 hours" in text, text
        m["lab"].now = DUE
        saved = created(c, plan(c))

        def simulate(saved):
            payload = event(saved, m["lab"].now)
            res = c.post(ROOT + "/simulate", json=payload)
            res.raise_for_status()
            ids = res.json()
            done(c, ids["job"])
            replay = c.post(ROOT + "/simulate", json=payload).json()
            assert replay["replay"] and ids["run"] == replay["run"]
            return record(c, ids["run"])

        draft = simulate(saved)
        assert len(reviews(c, draft["id"])) == 5
        after = read(c, "/reports")
        expect(after)
        assert after["counts"]["drafts"] == 5, after["counts"]
        for label in ["Morning digest", "Weekly analytics"]:
            plan_data = c.get(ROOT).json()["templates"][label]["rule"]
            saved = created(c, plan_data)
            rec = simulate(saved)
            expect(rec["review"]["month"])
            assert rec["review"]["days"] == (1 if label == "Morning digest" else 7)
        records = read(c, "/reports/records?metric=originals")
        assert len(records["items"]) == 5 and sum(len(v["outcomes"]) for v in records["items"]) == 4
        assert len(read(c, "/automations")["runs"]) == 3
        app.state.agenda_clock = lambda: CLOSE + timedelta(seconds=2)
        expect(read(c, "/reports?start=2027-01-01&end=2027-02-01&zone=Asia%2FKolkata"))
        app.state.agenda_clock = lambda: CLOSE + timedelta(days=1)
        assert read(c, "/reports?start=2027-01-01&end=2027-02-01")["cohort"]["rate"] is None
        stale_browser(host, m, b, private, net)
        grant = m["grant"]
        grant.accounts.memberships.remove(grant.user)
        try:
            assert c.get(API + "/reports").status_code == 401
            assert c.post(ROOT + "/simulate", json=event(saved, m["lab"].now)).status_code == 401
        finally:
            grant.accounts.memberships.add(grant.user)
        assert len(read(c, "/automations")["runs"]) == 3
        application_control(b, jobs[0])
        app.state.agenda_clock = lambda: CLOSE
        app.state.report_lab = None
        normal = read(c, "/reports")
        assert normal["counts"]["originals"] == 0 and normal["counts"]["drafts"] == 0
        print("Report, chat, digests, stale coverage passed. Six controls rejected.")
    assert not net
    print("External attempts", len(net))


def main():
    private = initialize()
    os.environ.update(
        CAREERPILOT_AGENDA="1",
        CAREERPILOT_REPORTS="1",
        CAREERPILOT_AUTOMATIONS="1",
        CAREERPILOT_LOCAL_JOBS="local",
    )
    verify(private)


if __name__ == "__main__":
    main()
