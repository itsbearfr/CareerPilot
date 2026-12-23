"""Synthetic sign-in and concurrent disposable workspace provisioning on loopback."""

import argparse
import os
import secrets
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from benchmark_ingestion import ROOT, initialize
from board_smoke import API, ORIGIN, provision, serving
from workbench_demo import cluster

URL_KEYS = (
    "TEST_DATABASE_URL",
    "DATABASE_URL",
    "BROWSER_TEST_DATABASE_URL",
    "OUTREACH_DATABASE_URL",
    "PILOT_DATABASE_URL",
)


def offline(net):
    def guard(event, args):
        if event in ("socket.connect", "socket.sendto", "socket.getaddrinfo"):
            address = args[0] if event == "socket.getaddrinfo" else args[1]
            if isinstance(address, tuple):
                address = address[0]
            if address not in (None, "127.0.0.1", "::1", "localhost"):
                net.append("external")
                raise PermissionError("offline")

    sys.addaudithook(guard)


def flags():
    os.environ.update(
        CAREERPILOT_STUDENT_LAB="1",
        CAREERPILOT_AGENDA="1",
        CAREERPILOT_REPORTS="1",
        CAREERPILOT_PREPARATION="1",
        CAREERPILOT_LOCAL_JOBS="local",
        CAREERPILOT_AUTOMATIONS="1",
    )


@contextmanager
def space(private, index, *, interrupt=False):
    from alembic import command
    from alembic.config import Config
    from app.dashboard import student
    from app.workbench.accounts import Principal
    from sqlalchemy import create_engine

    principal = Principal("demo-academy", "Study " + str(index + 1))
    receipt = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(dir=private, prefix="ingestion-s12-") as name:
        folder = Path(name).resolve()
        assert folder.parent == private.resolve()
        with cluster(folder, 45530 + index) as url:
            engine = create_engine(url, hide_parameters=True)
            args = engine, folder, principal
            try:

                def upgrade(partial=False):
                    with patch.dict(os.environ, dict.fromkeys(URL_KEYS, url)):
                        command.upgrade(
                            Config(str(ROOT / "alembic.ini")), "0001" if partial else "head"
                        )
                        if partial:
                            raise InterruptedError
                        provision(engine)

                if interrupt:
                    try:
                        student.provision(*args, receipt, lambda: upgrade(True))
                    except InterruptedError:
                        pass
                    else:
                        raise AssertionError("interruption missed")

                def setup():
                    student.provision(*args, receipt, upgrade)

                with ThreadPoolExecutor(2) as pool:
                    futures = [pool.submit(setup) for _ in range(2)]
                    for f in futures:
                        f.result()
                try:
                    student.provision(*args, receipt + "wrong", upgrade)
                except PermissionError:
                    pass
                else:
                    raise AssertionError("collision")
                yield engine, principal, folder
            finally:
                try:
                    student.target(engine, folder)
                finally:
                    engine.dispose()


def host_for(targets, rows, issuer):
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import namespace
    from app.dashboard.student import Directory, StudentHost

    people = Directory({namespace(p): (e, p, f) for e, p, f in targets}, issuer)
    apps = [
        create_dashboard(
            e,
            secrets.token_urlsafe(36),
            port=8022,
            accounts=people,
            principal=p,
            storage_root=f / "documents",
            profiles_enabled=True,
            aurora_enabled=True,
            aurora_connected=True,
            catalog=rows,
        )
        for e, p, f in targets
    ]
    return StudentHost(people, apps, 8022), apps


def grant(target, actor, role="owner"):
    from app.dashboard.student import change_access, subject

    change_access(target[0], target[1], subject(actor), role)


def login(stack, host, name, user):
    from app.dashboard.ownership import namespace
    from fastapi.testclient import TestClient

    c = stack.enter_context(
        TestClient(host, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
    )
    issuer = host.accounts.issuer
    proof = issuer.issue(name)
    c.cookies.set("cp_fixture", proof, domain="127.0.0.1", path="/")
    assert c.post("/student/signin").status_code == 303
    assert not issuer.consume(proof)
    first = c.cookies.get("cp_local")
    assert c.post("/student/open/" + namespace(user)).status_code == 303
    assert first != c.cookies.get("cp_local")
    return c


def onboarding(c, tag):
    from io import BytesIO

    from docx import Document

    assert c.get("/api/v2/profile").json() is None
    assert c.get(API).json()["saved"] == []
    assert c.post("/api/v2/profile", json={"timezone": "Asia/Kolkata"}).is_success
    stream = BytesIO()
    doc = Document()
    doc.add_paragraph("Fictional student. Python SQL FastAPI " + tag)
    doc.save(stream)
    raw = stream.getvalue()
    response = c.post(
        "/api/v2/resumes?expected_version=1", headers={"X-Document-Name": "test.docx"}, content=raw
    )
    assert response.is_success, response.status_code
    path = "/api/product/assistant/download/" + sha256(raw).hexdigest() + "/original"
    assert c.get(path).content == raw
    return path


def browser(host, targets, net, seconds):
    from app.dashboard.ownership import namespace
    from outreach_smoke import context
    from playwright.sync_api import expect, sync_playwright

    with serving(host), sync_playwright() as pw:
        web = pw.chromium.launch(
            headless=not seconds,
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            sessions = []
            for name, width, workspace in [("Robin", 1440, 1), ("Robyn", 390, 2), ("Peer", 390, 1)]:
                ctx = context(web, "unused", width, net)
                ctx.clear_cookies()
                ctx.add_cookies(
                    [
                        dict(
                            name="cp_fixture",
                            value=host.accounts.issuer.issue(name),
                            url=ORIGIN,
                            httpOnly=True,
                            sameSite="Strict",
                        )
                    ]
                )
                page = ctx.new_page()
                assets = []
                page.on(
                    "request",
                    lambda r, assets=assets: (
                        assets.append(r.url) if "PlannerPage-" in r.url and ".js" in r.url else None
                    ),
                )
                page.goto(ORIGIN + "/student")
                page.get_by_role("button", name="Sign in to the local demo").press("Enter")
                page.get_by_role("button", name="Study " + str(workspace)).press("Enter")
                expect(page.get_by_role("link", name="Workspaces and sign out")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                sessions.append((ctx, page))
            ctx, a = sessions[0]
            if seconds:
                a.wait_for_timeout(seconds * 1000)
                return
            assert not assets
            peer_page = sessions[2][1]
            with peer_page.expect_request("**/PlannerPage-*.js"):
                peer_page.goto(ORIGIN + "/v2/#/calendar")
            assert len(assets) == 1
            print("Planner assets at overview 0, calendar 1")
            other = sessions[1][1]
            peer = sessions[2][1]
            grant(targets[0], "Peer", "removed")
            peer.reload()
            expect(peer.get_by_role("heading", name="Access removed")).to_be_visible()
            second = ctx.new_page()
            second.goto(ORIGIN + "/student")

            def switch(route):
                prior = route.fetch()
                assert prior.status == 200
                res = ctx.request.post(
                    ORIGIN + "/student/open/" + namespace(targets[1][1]),
                    headers={"Origin": ORIGIN},
                    max_redirects=0,
                )
                assert res.status == 303
                route.fulfill(response=prior)

            a.route(ORIGIN + API, switch, times=1)
            a.reload()
            expect(a).to_have_url(ORIGIN + "/student")
            assert not a.locator(".shell").count()
            second.reload()
            second.get_by_role("button", name="Sign out").click()
            a.goto(ORIGIN + "/v2/")
            expect(a.get_by_role("heading", name="Sign in")).to_be_visible()
            expect(other.get_by_role("link", name="Workspaces and sign out")).to_be_visible()
            print("Two independent Chromium users and shared member, slow switch and logout passed")
        finally:
            web.close()


def verify(seconds=0):
    from app.dashboard import ownership, student
    from app.workbench.samples import listing
    from fastapi.testclient import TestClient

    private = ROOT / "private"
    net = []
    offline(net)
    with ExitStack() as stack:
        targets = [stack.enter_context(space(private, i, interrupt=not i)) for i in range(2)]
        one, two = targets
        grant(one, "Robin")
        grant(two, "Robyn")
        grant(one, "Peer", "member")
        grant(two, "Robin", "member")
        now = [1]
        issuer = student.FixtureIssuer(lambda: now[0])
        rows = [listing("same")]
        host, apps = host_for(targets, rows, issuer)
        a = login(stack, host, "Robin", one[1])
        b = login(stack, host, "Robyn", two[1])
        peer = login(stack, host, "Peer", one[1])
        assert a.get("/student/live").json() == {"live": True}
        assert a.get(API + "/health").json()["ready"]
        assert a.get("/api/product").status_code == 403
        assert (
            a.post("/student/logout", headers={"origin": "https://other.invalid"}).status_code
            == 403
        )
        assert b.post("/student/open/" + ownership.namespace(one[1])).status_code == 403
        assert peer.post(API + "/automations", json={}).status_code == 403
        from verify_occurrences import listener

        task_url = API + "/tasks/discovery"
        tasks = peer.get(API + "/tasks").json()
        version = a.get(API).json()["version"]
        assert peer.post(task_url, json={"version": version}).status_code == 403
        peer_grant = ownership.Grant(host.accounts, peer.cookies.get("cp_local"), one[1])
        with listener(apps[0], peer_grant, 8053) as trigger:
            trigger(dict(uid="b" * 32, revision=1, at="2027-01-08T02:30:00Z"), 403)
        assert a.get(API + "/tasks").json() == tasks
        assert a.get(API + "/automations").json()["runs"] == []
        control = a.post(task_url, json={"version": version})
        assert control.is_success and control.json()["status"] == "done", control.status_code
        assert len(peer.get(API + "/tasks").json()["tasks"]) == 1
        assert not b.get(API + "/tasks").json()["tasks"]
        print("Shared member inventory and machine writes denied. Owner positive control passed.")
        doc = onboarding(a, "First")
        assert peer.get(doc).is_success and not b.get(doc).is_success
        second = onboarding(b, "Second")
        assert not a.get(second).is_success
        assert a.get(API + "/jobs").json()["jobs"] == []
        assert a.get(API + "/reports").json()["counts"]["submissions"] == 0
        assert a.get(API + "/automations").json()["runs"] == []
        assert not a.get(API + "/assistant").json()["turns"]
        assert apps[0].state.assistant.root != apps[1].state.assistant.root
        snapshot = a.get(API).json()
        key = snapshot["roles"][0]["id"]
        assert a.put(
            API + "/bookmark",
            json=dict(
                key=key,
                saved=True,
                version=snapshot["version"],
                profileVersion=snapshot["profileVersion"],
            ),
        ).is_success
        assert peer.get(API).json()["saved"] and not b.get(API).json()["saved"]
        now[0] += 1801
        assert a.get(doc).status_code == 401
        host, _ = host_for(targets, rows, issuer)
        with TestClient(host, base_url=ORIGIN) as c:
            assert c.get(API, cookies={"cp_local": a.cookies.get("cp_local")}).status_code == 401
        assert login(stack, host, "Robin", one[1]).get(doc).is_success
        browser(host, targets, net, seconds)
        active = login(stack, host, "Robyn", two[1])
        assert active.get(API).is_success
        os.environ["CAREERPILOT_STUDENT_LAB"] = "0"
        assert active.get(API).status_code == 403
    assert not net
    print("Retry, collision, isolation, history and rollback passed. External attempts 0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=0, choices=range(601))
    args = parser.parse_args()
    initialize()
    flags()
    verify(args.seconds)
