"""Multi-session proof. Run only against fresh, script-owned loopback clusters."""

import os
import secrets
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from workbench_demo import ROOT, clean_environment, cluster

ORIGIN = "http://127.0.0.1:8021"
ROOT_API = "/api/v2/aurora"
DOCS = "/api/product/assistant"


def provision(stack, folder, account, accounts, index):
    from alembic import command
    from alembic.config import Config
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import OPERATOR, provision_empty, verify_database
    from app.profiles.database import upgrade
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    work = folder / str(index)
    work.mkdir()
    url = stack.enter_context(cluster(work, 45442 + index))
    for key in (
        "TEST_DATABASE_URL",
        "DATABASE_URL",
        "BROWSER_TEST_DATABASE_URL",
        "OUTREACH_DATABASE_URL",
        "PILOT_DATABASE_URL",
    ):
        os.environ[key] = url
    engine = create_engine(url, hide_parameters=True)
    stack.callback(engine.dispose)
    with engine.connect() as c:
        assert Path(c.scalar(text("show data_directory"))).resolve() == work / "data"
        assert c.scalar(text("select current_database()")) == "careerpilot_test"
    if account != OPERATOR:
        provision_empty(engine, account)
    for ini in ("alembic.ini", "browser_alembic.ini", "outreach_alembic.ini", "pilot_alembic.ini"):
        command.upgrade(Config(str(ROOT / ini)), "head")
    upgrade(engine)
    if account != OPERATOR:
        with Session(engine) as db:
            try:
                verify_database(db, "operator")
            except ValueError:
                pass
            else:
                raise AssertionError("member database mounted as operator")
    try:
        provision_empty(
            engine,
            next(p for p in accounts.memberships if p != OPERATOR),
        )
    except ValueError as exc:
        assert "existing_data" in str(exc)
    else:
        raise AssertionError("adopted preexisting data")
    app = create_dashboard(
        engine,
        secrets.token_urlsafe(36),
        port=8021,
        accounts=accounts,
        principal=account,
        storage_root=folder / "documents",
        assistant_config={"storage_root": folder / "legacy"} if account == OPERATOR else None,
        profiles_enabled=True,
        aurora_enabled=True,
        aurora_connected=True,
        catalog=[
            dict(
                title="Python Intern",
                company="Example Lab",
                required_skills=["Python"],
                location="Remote",
                description="Python internship",
                application_url="https://example.invalid/fixture",
                work_mode="remote",
                matching=[],
            )
        ],
    )
    from app.applications import assisted

    with Session(engine) as db, db.begin():
        assisted.prepare(
            db,
            dict(
                kind="real_opportunity_local_preparation",
                url="https://example.invalid/assisted",
                track="summer_2027",
                job_key="test:assisted",
                company="Example Lab",
                title="Case " + str(index),
                answers=[],
                blockers=[],
                package_hash="a" * 64,
            ),
            "fixture:record",
        )
    return app


def main():
    os.chdir(ROOT)
    if not (ROOT / "frontend/dist/index.html").is_file() or (ROOT / ".env").exists():
        raise RuntimeError("clean_worktree_and_frontend_build_required")
    os.environ.pop("TEST_DATABASE_URL", None)
    env = clean_environment()
    os.environ.clear()
    os.environ.update(env)
    os.environ["CAREERPILOT_LOCAL_REFERRALS"] = "1"
    sys.path.insert(0, str(ROOT / "backend"))
    from app.dashboard.ownership import OPERATOR, WorkspaceHost
    from app.workbench.accounts import Accounts, Principal

    owners = [OPERATOR, Principal("a", "one"), Principal("b", "two"), Principal("a", "two")]
    tokens = [secrets.token_urlsafe(36) for _ in owners]
    sessions = dict(zip(tokens, owners, strict=True))
    accounts = Accounts(sessions.get, set(owners), enabled=True)
    root = ROOT / "private"
    assert root.resolve().parent == ROOT.resolve()
    with tempfile.TemporaryDirectory(dir=root, prefix="r2-") as directory, ExitStack() as stack:
        folder = Path(directory).resolve()
        assert folder.parent == root.resolve()
        products = [
            provision(stack, folder, owner, accounts, index) for index, owner in enumerate(owners)
        ]
        host = WorkspaceHost(accounts, products)
        verify(host, products, tokens, sessions, owners)
        browser(host, tokens, sessions, owners)
    print("Isolated ownership smoke passed. Disposable clusters removed.")


def verify(host, products, tokens, sessions, owners):
    import hashlib
    from io import BytesIO

    from docx import Document
    from fastapi.testclient import TestClient

    def client(token):
        http = TestClient(host, base_url=ORIGIN, headers={"Origin": ORIGIN})
        http.cookies.set("cp_local", token)
        return http

    def snapshot(c):
        response = c.get(ROOT_API)
        assert response.status_code == 200, response.status_code
        return response.json()

    def update(c, path, method="POST", expected=200, **body):
        view = snapshot(c)
        if path in ("bookmark", "searches", "assistant"):
            body["profileVersion"] = view["profileVersion"]
        result = c.request(
            method, ROOT_API + "/" + path, json=dict(version=view["version"], **body)
        )
        assert result.status_code == expected, (path, result.status_code)
        return result.json()

    op, a, b, shared = [client(t) for t in tokens]
    assert client("").get(ROOT_API).status_code == 401
    assert op.get("/api/product").is_success
    assert "Case 0" in op.get(ROOT_API).text
    assert a.get("/api/product").status_code == 403
    assert a.get("/api/v2/legacy").status_code == 403
    assert a.post("/api/worker/run", json={}).status_code == 403
    assert a.get(ROOT_API + "?workspace=two").status_code == 403
    assert a.get(ROOT_API, headers={"X-Workspace": "two"}).status_code == 403
    assert a.post("/login", json={}).status_code == 403
    key = snapshot(a)["roles"][0]["id"]
    files = []
    for index, c in enumerate([a, b], 1):
        tag = "Fixture" + str(index)
        assert c.get("/api/v2/profile").json() is None
        assert c.post("/api/v2/profile", json={"timezone": "UTC"}).is_success
        pref = c.put(
            "/api/v2/preferences",
            json={"expected_version": 1, "preferences": {"target_roles": [tag]}},
        )
        assert pref.is_success and c.get("/api/v2/preferences").json()["target_roles"] == [tag]
        stream = BytesIO()
        doc = Document()
        doc.add_paragraph("Skills: Python, SQL, " + tag)
        doc.add_paragraph("Fictional career exercise with local evidence for review.")
        doc.save(stream)
        raw = stream.getvalue()
        sha = hashlib.sha256(raw).hexdigest()
        files.append(sha)
        upload = c.post(
            "/api/v2/resumes?expected_version=2",
            headers={"X-Document-Name": "fixture.docx"},
            content=raw,
        )
        assert upload.is_success, upload.status_code
        assert c.get(DOCS + "/download/" + sha + "/original").content == raw
        assert tag in c.get(DOCS + "/documents/" + sha).text
        assert len(c.get("/api/v2/profile/versions").json()) >= 2
        assert snapshot(c)["saved"] == []
        update(c, "bookmark", "PUT", key=key, saved=True)
        update(c, "searches", "PUT", name=tag, criteria={"text": "Python"})
        update(c, "reminders", title=tag, kind="interview", at="2027-10-03T03:00:00Z", excerpt=tag)
        assert tag in c.get(ROOT_API + "/events.ics").text
        update(
            c,
            "referrals",
            action="record",
            consent=True,
            alias=tag,
            company="Example Lab",
            reference=tag,
        )
        update(
            c, "assistant", text="Find remote Python internships " + tag, thread="synthetic-thread1"
        )
        assert tag in c.get(ROOT_API + "/assistant").text
        preview = update(c, "desk", key=key)
        update(c, "desk", key=key, action="keep", binding=preview["binding"])
        assert update(c, "tasks/documents")["status"] == "done"
        assert c.get(ROOT_API + "/tasks").json()["tasks"][0]["status"] == "done"
        assert c.get(ROOT_API + "/insights").json()["saved"] == 1
        data = snapshot(c)
        assert data["counts"]["drafts"] == 1 and data["counts"]["approvals"] == 1
        assert [v["title"] for v in data["applications"]] == ["Case " + str(index)]
        assert len(data["saved"]) == 1
    assert not snapshot(shared)["saved"] and not snapshot(shared)["searches"]
    assert snapshot(shared)["applications"][0]["title"] == "Case 3"
    assert shared.get("/api/v2/profile").json() is None
    assert len({p.state.assistant.root for p in products}) == 4
    before = snapshot(b)
    for path in [
        ROOT_API,
        "/api/v2/profile",
        ROOT_API + "/assistant",
        ROOT_API + "/events.ics",
        ROOT_API + "/referrals",
        ROOT_API + "/insights",
    ]:
        r = a.get(path)
        assert r.status_code == 200 and "Fixture2" not in r.text and "Case 2" not in r.text
    for path in ["/download/" + files[1] + "/original", "/documents/" + files[1]]:
        result = a.get(DOCS + path)
        assert result.status_code in (404, 409) and "Fixture2" not in result.text
    update(a, "searches", "PUT", 409, id=before["searches"][0]["id"], delete=True)
    ref = b.get(ROOT_API + "/referrals").json()[0]
    update(a, "referrals", expected=409, action="opt_out", key=ref["key"])
    assert b.get(ROOT_API + "/referrals").json()[0]["consent"]
    update(a, "bookmark", "PUT", key=key, saved=False)
    update(a, "desk", key=key, action="pause")
    assert not snapshot(a)["saved"] and snapshot(a)["counts"]["drafts"] == 0
    after = snapshot(b)
    for item in ("saved", "version", "counts", "searches", "applications"):
        assert before[item] == after[item]
    assert after["saved"] == [key]
    assert (
        a.post(
            ROOT_API + "/stage",
            json=dict(
                id=before["applications"][0]["id"],
                version=before["applications"][0]["version"],
                target="interview",
                note="Synthetic",
                confirm=True,
            ),
        ).status_code
        == 409
    )
    assert snapshot(b)["applications"] == before["applications"]
    assert a.get(ROOT_API + "/tasks").json()["tasks"][0]["count"] == 0
    assert shared.get(ROOT_API + "/tasks").json()["tasks"] == []
    assert not shared.get(ROOT_API + "/assistant").json()["turns"]
    assert shared.get(DOCS + "/download/" + files[0] + "/original").status_code == 409
    assert (
        a.get(
            ROOT_API, headers={"X-Workspace-Scope": b.get(ROOT_API).headers["X-Workspace-Scope"]}
        ).status_code
        == 401
    )
    print(
        "Private records, duplicate public keys, nested IDs, files and operator controls passed.",
        flush=True,
    )


def browser(host, tokens, sessions, owners):
    from threading import Thread
    from time import monotonic, sleep

    import uvicorn
    from playwright.sync_api import expect, sync_playwright

    server = uvicorn.Server(
        uvicorn.Config(host, host="127.0.0.1", port=8021, access_log=False, log_level="warning")
    )
    worker = Thread(target=server.run, daemon=True)
    worker.start()
    try:
        timeout = monotonic() + 25
        while not server.started:
            if not worker.is_alive() or monotonic() > timeout:
                raise RuntimeError("startup")
            sleep(0.05)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                pages = []
                external = []

                def guard(route):
                    if not route.request.url.startswith(ORIGIN + "/"):
                        external.append(True)
                        return route.abort()
                    route.continue_()

                for i in [1, 2, 3]:
                    ctx = browser.new_context(service_workers="block")
                    ctx.add_cookies(
                        [
                            dict(
                                name="cp_local",
                                value=tokens[i],
                                url=ORIGIN,
                                httpOnly=True,
                                sameSite="Strict",
                            )
                        ]
                    )
                    ctx.route("**/*", guard)
                    page = ctx.new_page()
                    pages.append(page)
                    page.goto(ORIGIN + "/v2/#/applications")
                    expect(page.locator("body")).to_contain_text("Case " + str(i))
                    expect(page.locator("body")).not_to_contain_text("Case 0")
                a, b, shared = pages
                expect(a.locator("body")).not_to_contain_text("Case 2")
                expect(b.locator("body")).not_to_contain_text("Case 1")

                # Buffer a real successful response until the host has changed the active workspace.
                def switch(route):
                    original = route.fetch()
                    assert original.status == 200
                    sessions[tokens[1]] = owners[3]
                    route.fulfill(response=original)

                a.route(ORIGIN + ROOT_API, switch, times=1)
                a.reload()
                expect(a.locator("body")).to_contain_text("session expired")
                expect(a.locator("body")).not_to_contain_text("Case 1")
                a.reload()
                expect(a.locator("body")).to_contain_text("Case 3")
                host.accounts.memberships.remove(owners[3])
                shared.evaluate("window.dispatchEvent(new Event('focus'))")
                expect(shared.locator("body")).to_contain_text("session expired")
                expect(shared.locator("body")).not_to_contain_text("Case 3")
                expect(b.locator("body")).to_contain_text("Case 2")
                assert not external
                print("Browser isolation, delayed prior response, switch and revocation passed.")
            finally:
                browser.close()
    finally:
        server.should_exit = True
        worker.join(15)


if __name__ == "__main__":
    main()
