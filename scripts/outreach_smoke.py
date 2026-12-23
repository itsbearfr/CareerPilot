"""Authenticated, offline, disposable outreach rehearsal. No provider configuration."""

import argparse
import socket
from contextlib import ExitStack, contextmanager
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import httpx
from benchmark_ingestion import ROOT, database, initialize
from board_smoke import API, ORIGIN, client, provision, read, serving
from conversation_smoke import COMPARE, FIND, FOLLOW, PREVIEW, Frozen, fixtures
from matching_smoke import NOW, application

PATH = API + "/outreach"


def pdf(label):
    from reportlab.pdfgen.canvas import Canvas

    file = BytesIO()
    page = Canvas(file, invariant=1)
    for i, line in enumerate(
        [
            label,
            "Backend software engineering student",
            "Python SQL FastAPI",
            "Built a FastAPI search project with Python and SQL.",
        ]
    ):
        page.drawString(40, 760 - i * 28, line)
    page.save()
    return file.getvalue()


def fixture_sessions(app):
    from app.dashboard.ownership import namespace
    from sqlalchemy.orm import sessionmaker

    demo = app.state.outreach_rehearsal
    sessions = sessionmaker(demo.engine)
    with sessions() as s:
        demo.verify(s, namespace(app.state.principal))
    return sessions


def candidate(c, app, label="Synthetic student"):
    from app.assistant.service import Workspace
    from app.workbench.samples import seed

    v = seed(c)
    for n in (1, 2):
        res = c.post(
            "/api/v2/resumes",
            params={"expected_version": v["version"]},
            content=pdf(f"{label} {n}"),
            headers={"X-Document-Name": "student.pdf", "Content-Type": "application/octet-stream"},
        )
        res.raise_for_status()
        v = res.json()
        if n == 1:
            doc = v["resumes"][0]["document_id"]
            Workspace(
                fixture_sessions(app),
                app.state.assistant.root,
                intelligence=app.state.assistant.intelligence,
            ).approve_base(doc, doc, True)
    return v["resumes"]


def employer(s, job, slug, now=NOW):
    from app.applications.domain import digest
    from app.campaigns.contact_verification import evidence
    from app.models import RecruiterContact

    email = f"jobs@{slug}.invalid"
    url = f"https://{slug}.invalid/jobs"
    assert slug.isalnum()
    c = RecruiterContact(
        id=str(uuid4()),
        email=email,
        company_key=digest(job["company"]),
        discovered_at=now,
        verified=True,
        details={"prospect": {"company": job["company"]}},
    )
    captured = (
        f"Careers. Software platform using Python and SQL. Hiring team "
        f'<a href="mailto:{email}">{email}</a>'
    ).encode()
    checked = evidence(
        c,
        url,
        captured,
        {"profile": {"candidate": {"skills": {"status": "verified", "value": ["Python", "SQL"]}}}},
        now,
    )
    proof = checked["professional_verification"]
    if job.get("route") == "invited_email":
        proof.update(purpose="current_job_invitation", listing=job["application_url"])
    c.details = {
        **checked,
        "clearance": dict(
            recipient=email,
            company_domain=slug + ".invalid",
            professional=True,
            opt_out=False,
            prior_correspondence=False,
            checked_at=now.isoformat(),
            source_evidence_sha256=proof["evidence_sha256"],
        ),
    }
    s.add(c)
    return c


def jobs():
    rows = fixtures()
    rows[15].update(
        route="invited_email",
        invitation="Email applications invited",
        instructions="Attach one PDF and identify the role.",
        advertised_email="jobs@invited.invalid",
    )
    return rows


def outside(log):
    def deny(*a, **kw):
        log.append("blocked")
        raise AssertionError("external_attempt")

    return deny


@contextmanager
def isolated(private, network, port=45491, workspace="outreach"):
    with ExitStack() as stack:
        target = stack.enter_context(
            database(private, port, workspace, account="student" + workspace)
        )
        provision(target[0])
        stack.enter_context(patch("app.dashboard.aurora_assistant.datetime", Frozen))
        yield target
        assert not network


def host_for(stack, targets, rows, network):
    from app.dashboard.ownership import namespace
    from app.workbench.simulation import Recording, Rehearsal, prepare_fixture

    host, tokens = application(stack, targets, rows)
    deny = outside(network)
    stack.enter_context(patch.object(httpx.HTTPTransport, "handle_request", deny))
    stack.enter_context(patch("app.browser.passive.public_addresses", deny))
    original = socket.socket.connect

    def restricted(sock, address):
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            deny()
        return original(sock, address)

    stack.enter_context(patch.object(socket.socket, "connect", restricted))
    apps = []
    for engine, owner, folder in targets:
        app = host.products[namespace(owner)]
        app.state.outreach_rehearsal = Rehearsal(
            engine, namespace(owner), folder, NOW, Recording(engine)
        )
        from app.workbench.mail_review import History

        demo = app.state.outreach_rehearsal
        demo.history = History(demo.sender, demo.owner)
        prepare_fixture(app.state.outreach_rehearsal)
        app.state.assistant.outreach_command = deny
        apps.append(app)
    return host, tokens, apps


def post(c, **body):
    resp = c.post(PATH, json={"version": read(c, "/outreach")["version"], **body})
    resp.raise_for_status()
    return resp.json()


def no_effect(engine):
    from evaluate_assistant import snapshot

    _, _, counts = snapshot(engine)[0]
    assert not any(counts.values()), counts


def check_routes(c, app, rows, docs):
    from app.opportunities.identity import legacy_key

    invited = post(c, key=legacy_key(rows[15]), document=docs[1]["document_id"])
    assert invited["kind"] == "application" and not invited["holds"] and invited["cover"]
    assert invited["recipient"] == rows[15]["advertised_email"]
    for i in (1, 13, 16):
        blocked = post(c, key=legacy_key(rows[i]))
        assert not blocked["recipient"] and not blocked["body"] and blocked["holds"]
    assert post(c, key=legacy_key(rows[0]), recipient="other@monthly.invalid")["holds"]
    doc = docs[1]["document_id"]
    path = app.state.assistant.download(doc, "original")
    raw = path.read_bytes()
    try:
        path.write_bytes(pdf("Altered synthetic bytes"))
        assert (
            c.post(
                PATH, json=dict(version=read(c)["version"], key=legacy_key(rows[0]), document=doc)
            ).status_code
            == 409
        )
    finally:
        path.write_bytes(raw)
    assert app.state.assistant.read()["base_id"] == docs[0]["document_id"]


def screens(width, stage, p, folder):
    area = p.locator(".outreach")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    violations = area.evaluate("""async el=>(await axe.run(el)).violations.map(v=>v.id)""")
    assert not violations, violations
    p.evaluate("window.scrollTo({top:0, behavior:'instant'})")
    p.screenshot(path=folder / f"{width}-{stage}.png", full_page=True)


def context(browser, token, width, network):
    theme = "dark" if width > 600 else "light"
    ctx = browser.new_context(
        viewport=dict(width=width, height=890),
        color_scheme=theme,
        reduced_motion="reduce",
        service_workers="block",
    )
    ctx.add_init_script(path=ROOT / "frontend/node_modules/axe-core/axe.min.js")
    ctx.add_init_script(f"localStorage.setItem('aurora:theme','{theme}')")
    ctx.add_cookies(
        [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
    )

    def guard(route):
        if route.request.url.startswith(ORIGIN + "/"):
            return route.continue_()
        network.append("browser")
        return route.abort()

    ctx.route("**/*", guard)
    ctx.route_web_socket("**/*", lambda ws: outside(network)())
    return ctx


def journey(p, rows, width, folder, engine):
    from playwright.sync_api import expect

    p.goto(ORIGIN + "/v2/")
    command = p.get_by_label("Search local opportunities", exact=True)
    command.fill(FIND)
    p.get_by_role("button", name="Ask assistant", exact=True).click()
    box = p.get_by_role("dialog", name="Local assistant")
    expect(box.get_by_text("Matches · 4", exact=True)).to_be_visible()
    for q in (FOLLOW, COMPARE, PREVIEW):
        if q == PREVIEW:
            rows.reverse()
        prompt = box.get_by_label("Ask local assistant", exact=True)
        expect(box.get_by_text("Updating conversation…", exact=False)).to_have_count(0)
        prompt.fill(q)
        prompt.press("Enter")
        expect(box.locator(".question").last).to_have_text(q)
    expect(box.locator(".draft")).to_contain_text("Example monthly")
    no_effect(engine)
    box.get_by_role("link", name="Open in Outreach").press("Enter")
    area = p.locator(".outreach")
    expect(area).to_contain_text("Disposable simulation")
    expect(area.get_by_label("Recipient")).to_have_value("jobs@monthly.invalid")
    area.get_by_label("Résumé", exact=True).select_option(index=2)
    save = area.get_by_role("button", name="Save local review")
    expect(save).to_be_disabled()
    area.get_by_role("button", name="Revalidate", exact=True).click()
    expect(save).to_be_enabled()
    expect(area).to_contain_text("SHA-256")
    save.press("Enter")
    expect(area.get_by_role("button", name="Save revision")).to_be_visible()
    expect(area).to_contain_text("Review queue · 1")
    expect(area).to_contain_text("Ready for review")
    no_effect(engine)
    screens(width, "saved", p, folder)
    return p.url


def stopped(app, c):
    from app.models import CommunicationNotification, IncomingCommunication
    from evaluate_outreach import check
    from sqlalchemy import select

    stats = check(app, 1)
    with fixture_sessions(app)() as s:
        events = s.scalars(select(IncomingCommunication)).all()
        notices = s.scalars(select(CommunicationNotification)).all()
        assert len(events) == len(notices) == 1
        assert notices[0].payload["message_id"] == events[0].message_id
    saved = read(c, "/outreach")["items"][0]
    assert saved["timeline"]["decision"] == "Follow-up stopped"
    assert len(saved["timeline"]["events"]) == 1 and saved["delivery"] == "unknown"
    link = read(c)["outreach"]["roles"][0]
    assert link["role"] == saved["roleKey"] and "Follow-up stopped" in link["tracking"]
    print("Stopped", stats, "events", len(events), "notices", len(notices), flush=True)


def run(private, width, demo=False, seconds=600):
    from playwright.sync_api import expect, sync_playwright

    network = []
    rows = jobs()
    from benchmark_ingestion import evidence_root

    folder = evidence_root(private, "v2-r7") / "screens-c"
    assert folder.resolve().parent.parent == private
    folder.mkdir(exist_ok=True, parents=True)
    with isolated(private, network) as target, sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=not demo,
            executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            if demo
            else None,
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        for restart in range(3):
            with ExitStack() as stack:
                host, tokens, apps = host_for(stack, [target], rows, network)
                app = apps[0]
                c = stack.enter_context(client(host, tokens[0]))
                if not restart:
                    docs = candidate(c, app)
                    with fixture_sessions(app).begin() as s:
                        employer(s, rows[0], "monthly")
                        employer(s, rows[15], "invited")
                    check_routes(c, app, rows, docs)
                stack.enter_context(serving(host))
                ctx = context(browser, tokens[0], width, network)
                p = ctx.new_page()
                errors = []
                p.on("pageerror", lambda _, errors=errors: errors.append("browser"))
                if demo:
                    p.goto(ORIGIN + "/v2/")
                    p.get_by_label("Search local opportunities", exact=True).fill(FIND)
                    print("Disposable simulation. Close the tab to discard.", flush=True)
                    from playwright.sync_api import TimeoutError as PlaywrightTimeout

                    no_effect(target[0])
                    try:
                        p.wait_for_event("close", timeout=seconds * 1000)
                    except PlaywrightTimeout:
                        ctx.close()
                    assert not errors
                    break
                if not restart:
                    url = journey(p, rows, width, folder, target[0])
                    saved = read(c, "/outreach")["items"][0]
                    assert read(c)["counts"]["drafts"] == 1
                    assert saved["attachment"]["sha256"] == docs[1]["document_id"]
                    rows.reverse()
                elif restart == 1:
                    p.goto(url)
                    expect(p.locator(".outreach")).to_contain_text("Ready for review")
                    item = read(c, "/outreach")["items"][0]
                    assert item == saved and item["company"] == "Example monthly"
                    no_effect(target[0])
                    screens(width, "restart", p, folder)
                    from evaluate_outreach import check

                    area = p.locator(".outreach")
                    approve = area.get_by_role("button", name="Approve this simulation", exact=True)
                    approve.press("Enter")
                    send = area.get_by_role("button", name="Simulate send", exact=True)
                    expect(send).to_be_enabled()
                    check(app, 0)
                    subject = area.get_by_label("Subject", exact=True)
                    previous = subject.input_value()
                    subject.fill("Different")
                    expect(send).to_be_disabled()
                    expect(area).to_contain_text("Changed fields")
                    subject.fill(previous)
                    send.press("Enter")
                    expect(area).to_contain_text("Simulated acceptance", timeout=12000)
                    expect(area).to_contain_text("Delivery unknown")
                    check(app, 1)
                    p.reload()
                    expect(area).to_contain_text("Simulated acceptance")
                    expect(area).to_contain_text("Review queue · 0")
                    screens(width, "accepted", p, folder)
                    check(app, 1)
                    area.get_by_role("button", name="Check simulated history").press("Enter")
                    expect(area).to_contain_text("confirmed zero")
                    area.get_by_role("button", name="Add fictional recruiter reply").press("Enter")
                    expect(area).to_contain_text("Follow-up stopped")
                    expect(area).to_contain_text("Friday at 3")
                    expect(area).to_contain_text("Time zone unknown")
                    screens(width, "reply", p, folder)
                    with p.expect_response(lambda r: r.url.endswith("/outreach/monitor")):
                        area.get_by_role("button", name="Replay fictional reply").click()
                    expect(area.locator("ol li")).to_have_count(1)
                    stopped(app, c)
                else:
                    from datetime import timedelta

                    demo_state = app.state.outreach_rehearsal
                    for day in [4, 6, 9, 10]:
                        demo_state.now = NOW + timedelta(days=day)
                        stopped(app, c)
                    p.goto(url)
                    expect(p.locator(".outreach")).to_contain_text("Follow-up stopped")
                    expect(p.locator(".outreach")).to_contain_text("Coverage stale")
                    for page in ["calendar", "applications", ""]:
                        p.goto(ORIGIN + "/v2/#/" + page)
                        expect(p.get_by_label("Simulated conversations")).to_contain_text(
                            "Follow-up stopped"
                        )
                    p.goto(ORIGIN + "/v2/#/discover")
                    expect(
                        p.get_by_role("heading", name="Discover internships", exact=True)
                    ).to_be_visible()
                    card = p.locator(".role-card").filter(has_text="Example monthly")
                    card.locator("h3 button").first.click(timeout=8000)
                    expect(p.get_by_role("dialog")).to_contain_text("Follow-up stopped")
                    p.keyboard.press("Escape")
                    p.goto(ORIGIN + "/v2/#/")
                    cmd = p.get_by_label("Search local opportunities", exact=True)
                    cmd.fill("Outreach status")
                    p.get_by_role("button", name="Ask assistant", exact=True).click()
                    box = p.get_by_role("dialog", name="Local assistant")
                    expect(box).to_contain_text("Follow-up stopped")
                    stopped(app, c)
                assert not errors
                ctx.close()
        browser.close()
    print(
        "Outreach",
        width,
        "demo closed" if demo else "restart passed",
        "External attempts",
        len(network),
        flush=True,
    )


def boundaries(private):
    from app.opportunities.identity import legacy_key
    from playwright.sync_api import expect, sync_playwright

    network = []
    rows = jobs()
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, network, 45491 + i, "owner" + str(i)))
            for i in range(2)
        ]
        host, tokens, apps = host_for(stack, targets, rows, network)
        first, second = [stack.enter_context(client(host, t)) for t in tokens]
        candidate(first, apps[0])
        foreign = candidate(second, apps[1], "Second fixture")[0]["document_id"]
        key = legacy_key(rows[0])
        response = first.post(
            PATH, json=dict(version=read(first)["version"], key=key, document=foreign)
        )
        assert response.status_code == 409 and foreign not in response.text
        # Persist a legacy desk item with the bridge disabled, then upgrade in place.
        with patch.dict("os.environ", CAREERPILOT_AURORA_OUTREACH="0"):
            request = dict(version=read(first)["version"], key=legacy_key(rows[15]))
            legacy = first.post(API + "/desk", json=request).json()
            saved_old = first.post(
                API + "/desk", json={**request, "action": "keep", "binding": legacy["binding"]}
            )
            assert saved_old.is_success
        assert read(first, "/desk")["items"] == [saved_old.json()]
        draft = post(first, key=key)
        saved = post(
            first, key=key, action="save", operation=str(uuid4()), binding=draft["binding"]
        )
        assert read(second, "/outreach")["items"] == []
        stack.enter_context(serving(host))
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch()
        stack.callback(browser.close)
        a, b = [context(browser, t, 1100, network).new_page() for t in tokens]
        url = ORIGIN + "/v2/#/outreach?key=" + saved["key"]
        a.goto(url)
        b.goto(url)
        expect(a.locator(".outreach article")).to_contain_text("Example monthly")
        expect(b.locator(".outreach [role=alert]")).to_be_visible()
        expect(b.locator(".outreach")).not_to_contain_text("Example monthly")
        a.locator(".outreach").get_by_label("Subject").fill("Unsaved")
        expect(a.locator(".outreach")).to_contain_text("Unsaved changes")
        a.once("dialog", lambda d: d.dismiss())
        a.locator(".outreach").get_by_text("Review desk", exact=True).click()
        expect(a.locator(".outreach")).to_contain_text("Unsaved changes")
        a.reload()
        expect(a.locator(".outreach").get_by_label("Subject")).to_have_value(saved["subject"])
        with patch.dict("os.environ", CAREERPILOT_AURORA_OUTREACH="0"):
            assert (
                read(first, "/desk")["items"] == [saved_old.json()]
                and first.get(PATH).status_code == 404
            )
        host.accounts.memberships.remove(targets[0][1])
        a.locator(".outreach").get_by_role("button", name="Revalidate", exact=True).click()
        expect(a.locator(".outreach article")).to_have_count(0)
        assert first.get(PATH).status_code == 401
        with patch.dict("os.environ", CAREERPILOT_AURORA_OUTREACH="0"):
            assert second.get(PATH).status_code == 404
            b.goto(ORIGIN + "/v2/#/desk")
            expect(b.get_by_role("heading", name="Review desk", exact=True)).to_be_visible()
            expect(b.locator("a[href*=outreach]")).to_have_count(0)
            assert second.get(API + "/desk").is_success
        for engine, _, _ in targets:
            no_effect(engine)
    print(
        "Owners, foreign PDF, revoked session and legacy desk passed. External attempts",
        len(network),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--boundaries", action="store_true")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 1800:
        parser.error("Choose 10 to 1800 seconds")
    private = initialize()
    if args.boundaries:
        return boundaries(private)
    for width in [1440] if args.demo else [1440, 390]:
        run(private, width, args.demo, args.seconds)


if __name__ == "__main__":
    main()
