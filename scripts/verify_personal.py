"""Reopen one private installation twice, then discard only the owned test cluster."""

import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from board_smoke import API, client
from personal_workspace import database, environment, window
from student_identity import offline
from workbench_demo import cluster


def check_scan(page, host):
    from io import BytesIO

    from app.workbench import scan
    from PIL import Image, ImageDraw, ImageFont
    from playwright.sync_api import expect

    (product,) = host.products.values()
    assert not scan.allowed(product)
    page.reload()
    image = Image.new("RGB", (960, 300), "white")
    content = "Student Example\nSkills\nPython, FastAPI, SQL\nData engineering internship"
    ImageDraw.Draw(image).multiline_text(
        (24, 18), content, font=ImageFont.truetype("arial.ttf", 44), fill="black", spacing=14
    )
    raw = BytesIO()
    image.save(raw, format="PDF", resolution=120, quality=96)
    with page.expect_response("**/library/inspect") as captured:
        page.get_by_label("Inspect a CV").set_input_files(
            dict(name="scan.pdf", mimeType="application/pdf", buffer=raw.getvalue())
        )
    assert captured.value.ok
    key = captured.value.json()["source"]
    button = page.get_by_role("button", name="Recognize this scan locally")
    expect(button).to_have_count(0)

    def call(path, payload=None):
        return page.evaluate(
            """async ([path,payload])=>{
           const scope=document.documentElement.dataset.scope
           const headers=scope?{'X-Workspace-Scope':scope}:{}
           const r=await fetch(path,payload?{method:'POST',
                 headers:{...headers,'Content-Type':'application/json'},
                 body:JSON.stringify(payload)}:{headers})
           return {status:r.status,body:r.ok ? await r.json():null}
        }""",
            [path, payload],
        )

    api = API + "/studio/library"
    assert call(api + "/scan", dict(source=key))["status"] == 404
    prior = call(api)["body"]
    product.state.scan_enabled = True
    try:
        page.reload()
        page.get_by_role("button", name="Source 1", exact=False).click()
        with page.expect_response("**/library/scan", timeout=35000) as response:
            button.click()
        assert response.value.ok, response.value.status
        record = response.value.json()
        assert record["status"] == "unreadable_or_scanned" and record["ocr"] == "windows-en-US"
        assert any(p["value"] == "Python" for p in record["proposals"])
        expect(page.get_by_text("English OCR preview", exact=False)).to_be_visible()
        inputs = page.locator(".library form").get_by_label("Fact text", exact=True)
        assert inputs.count() == len(record["proposals"])
        assert not page.locator(".library form input[type=checkbox]:checked").count()
        assert call(api + "/scan", dict(source=key))["body"] == record
        assert (
            call(
                api + "/review",
                dict(expected_version=prior["profile"]["version"], source=key, approveBase=True),
            )["status"]
            == 409
        )
        after = call(api)["body"]
        assert prior["profile"] == after["profile"] and prior["base"] == after["base"]
    finally:
        product.state.scan_enabled = False
    assert call(api + "/scan", dict(source=key))["status"] == 404
    print(
        "Real Windows English OCR, explicit review and replay, no profile or base changes",
        flush=True,
    )


def check_advice(page, host):
    import json

    import httpx
    from app.intelligence.local import LocalStructuredProvider
    from app.intelligence.runtime import Intelligence, ModelConfig
    from playwright.sync_api import expect

    (app,) = host.products.values()
    previous = app.state.assistant.intelligence
    model = "fixture:latest"
    digest = "a" * 64
    calls = []

    def fixture(req):
        calls.append(req.url.path)
        if req.url.path == "/api/tags":
            return httpx.Response(200, json=dict(models=[dict(name=model, digest=digest)]))
        answer = dict(template="summary", fact_ids=["r1"], company_fact_ids=[])
        return httpx.Response(
            200,
            json=dict(
                done=True,
                done_reason="stop",
                prompt_eval_count=31,
                eval_count=6,
                message=dict(content=json.dumps(answer)),
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
        app.state.assistant.intelligence = Intelligence(
            app.state.sessions,
            ModelConfig(provider="local", model=model, local_model_digest=digest),
            LocalStructuredProvider(model, client, digest),
        )
        try:
            page.reload()
            page.get_by_text("Use a private description", exact=True).click()
            page.get_by_label("Pasted description").fill("Required: FastAPI, Python, SQL")

            def click(name):
                page.locator(".tailor").get_by_role("button", name=name, exact=True).click()

            click("Prepare local draft")
            page.get_by_text("Local AI ordering", exact=True).click()
            rows = page.locator(".decision .compare p:first-child")
            before = rows.all_inner_texts()
            click("Suggest evidence order")
            expect(page.get_by_text("Selected for emphasis", exact=True)).to_be_visible()
            assert rows.all_inner_texts() == before
            click("Apply proposed order")
            assert rows.all_inner_texts() != before
            click("Undo")
            assert rows.all_inner_texts() == before
            click("Check preview")
            expect(
                page.get_by_text("Preview checked against confirmed evidence.", exact=True)
            ).to_be_visible()
            assert calls == ["/api/tags", "/api/chat"]
            print("Mocked local model, manual review, apply and undo passed", flush=True)
        finally:
            app.state.assistant.intelligence = previous


def check_repository(page, host):
    import base64

    import httpx
    from app.workbench.library import Repository
    from app.workbench.project_reader import PreparedPreview, PublicReader
    from personal_desktop import bind_preview
    from playwright.sync_api import expect

    page.goto("http://127.0.0.1:8022/v2/#/studio")
    page.get_by_text("Selected GitHub project", exact=True).click()
    expect(page.get_by_text("No active repository selection", exact=False)).to_be_visible()
    picked = Repository(name="sample/fixture", revision="a" * 40)
    calls = []
    url = f"https://github.com/{picked.name}/blob/{picked.revision}/{picked.path}"

    def fixture(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(
                200, json=dict(full_name=picked.name, fork=True, private=False, visibility="public")
            )
        text = b"Untrusted <b>Team project</b>. Add Redis"
        return httpx.Response(
            200,
            json=dict(
                path=picked.path,
                html_url=url,
                type="file",
                encoding="base64",
                content=base64.b64encode(text).decode(),
                size=len(text),
            ),
        )

    (app,) = host.products.values()
    prepared = PreparedPreview(PublicReader(picked, httpx.MockTransport(fixture)))
    assert len(calls) == 2 and prepared.available()
    bind_preview(host, prepared)
    page.reload()
    page.get_by_text("Selected GitHub project", exact=True).click()
    page.get_by_role("button", name="Preview selected project").click()
    expect(page.locator(".library blockquote")).to_contain_text("<b>Team project</b>")
    page.get_by_role("button", name="Propose this link").click()
    expect(page.get_by_label("Fact text", exact=True)).to_have_value(url)
    expect(page.get_by_label("I confirm this fact", exact=False)).not_to_be_checked()
    page.get_by_role("button", name="Save evidence revision").click()
    expect(page.locator(".library summary").filter(has_text=url)).to_contain_text("proposed")
    page.reload()
    expect(page.locator(".library summary").filter(has_text=url)).to_contain_text("proposed")
    assert len(calls) == 2 and not app.state.studio_repository_reader.available()
    print("Recorded repository and README, two fake GETs, proposed link only", flush=True)


def check_matching(page):
    """Prove real cold and cached ranking through the personal browser and database."""
    from time import perf_counter

    from app.intelligence.semantic import MODEL_REVISION
    from app.workbench.ranking import model

    page.goto("http://127.0.0.1:8022/v2/#/discover")
    page.get_by_text("Personalised search & match evidence", exact=True).click()
    page.get_by_label("Preferred terms", exact=True).fill("Backend")
    page.get_by_role("combobox", name="Other unknowns").select_option("include")
    page.get_by_role("combobox", name="unknown pay").select_option("include")
    retrieval = page.get_by_role("combobox", name="retrieval", exact=True)
    first = None
    hits = misses = 0
    model.cache_clear()
    for method in ("minilm", "minilm", "hybrid", "rrf"):
        retrieval.select_option(method)
        start = perf_counter()
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith("/aurora/ranking")
        ) as reply:
            page.get_by_role("button", name="Check matches", exact=True).click()
        assert reply.value.ok
        result = reply.value.json()
        info = result["info"]
        assert info["method"] == method and info["revision"] == MODEL_REVISION
        assert not info.get("fallback") and info["totals"]["matches"] > 0
        current = [r["key"] for r in result["groups"]["matches"]]
        if first is not None:
            assert model().hits > hits and model().misses == misses
            assert set(current) == set(first)
            if method == "minilm":
                assert first == current
        else:
            hits, misses = model().hits, model().misses
            assert misses >= 2
            first = current
        print("Local matching", method, "ms", round(1000 * (perf_counter() - start), 1))
    retrieval.select_option("keyword")
    page.reload()


def check_trial(page):
    from playwright.sync_api import expect

    page.set_default_timeout(8000)
    page.goto("http://127.0.0.1:8022/v2/#/discover")
    page.get_by_text("Personalised search & match evidence", exact=True).click()
    page.get_by_text("Local relevance experiment", exact=True).click()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    expect(button("Evaluate labels")).to_be_disabled()
    expect(page.get_by_text("No verified local reranker.", exact=False)).to_be_visible()
    expect(page.get_by_role("spinbutton", name="Local reranker")).to_be_disabled()
    page.get_by_label("Preferred terms", exact=True).fill("Backend")
    page.get_by_role("combobox", name="Other unknowns").select_option("include")
    page.get_by_role("combobox", name="unknown pay").select_option("include")
    button("Check matches").click()
    match = page.locator(".refine summary").filter(has_text="Backend intern")
    match.click()
    priority = match.inner_text()
    expect(button("Relevant for experiment")).to_have_count(0)
    page.get_by_label("Allow local experiment labels", exact=False).check()
    # Hold one background read until another label is committed. The real fetch,
    # workspace cookie, abort signal and version checks all remain in force.
    page.evaluate(
        """() => {
          const original = window.fetch.bind(window)
          const state = window.searchProbe = {writes:0, held:false, cancelled:false, resumed:false}
          let release
          const ready = new Promise(resolve => {release=resolve})
          window.fetch = async (input, options) => {
            const path = new URL(input, location.href).pathname
            if (path === '/api/v2/aurora/ranking/experiment') {
              const n = ++state.writes
              const response = await original(input,options)
              if (n === 2) release()
              return response
            }
            if (path === '/api/v2/aurora/search') {
              if (state.writes === 1 && !state.held) {
                state.held = true
                await ready
                state.cancelled = options.signal.aborted
              } else if (state.writes >= 2) {
                const response = await original(input,options)
                if (response.ok) state.resumed = true
                return response
              }
            }
            return original(input,options)
          }
        }"""
    )
    for action, count in [
        ("Relevant for experiment", 1),
        ("Not relevant for experiment", 1),
        ("Withdraw trial label", 0),
        ("Relevant for experiment", 1),
    ]:
        with page.expect_response("**/ranking/experiment") as received:
            button(action).click()
        assert received.value.ok
        assert received.value.json() == dict(count=count)
        if action == "Not relevant for experiment":
            assert page.evaluate("window.searchProbe.cancelled")
        if action == "Relevant for experiment":
            page.wait_for_function("() => window.searchProbe.held")
    page.wait_for_function("() => window.searchProbe.resumed")
    button("Evaluate labels").click()
    expect(page.get_by_text("1 label stored. At least", exact=False)).to_be_visible()
    button("Clear experiment labels").click()
    button("Cancel removal").click()
    button("Clear experiment labels").click()
    button("Confirm removal of all experiment labels").click()
    expect(page.get_by_text("0 labels stored.", exact=True)).to_be_visible()
    button("Check matches").click()
    expect(match).to_have_text(priority)
    print(
        "Explicit trial consent, relabel, withdraw, hold, cancel, clear, priority passed",
        flush=True,
    )


def populate(c):
    from hashlib import sha256
    from io import BytesIO

    from app.opportunities.identity import legacy_key
    from app.workbench.samples import seed
    from docx import Document

    assert c.get("/api/v2/profile").json() is None
    assert c.get(API).json()["saved"] == []
    seed(c)
    profile = c.get("/api/v2/profile").json()
    assert profile["facts"] and all(f["status"] == "confirmed" for f in profile["facts"])
    doc = Document()
    doc.add_paragraph("Fictional student. Python SQL FastAPI")
    stream = BytesIO()
    doc.save(stream)
    raw = stream.getvalue()
    response = c.post(
        "/api/v2/resumes?expected_version=" + str(profile["version"]),
        headers={"X-Document-Name": "test.docx"},
        content=raw,
    )
    assert response.is_success, response.status_code
    path = "/api/product/assistant/download/" + sha256(raw).hexdigest() + "/original"
    assert c.get(path).content == raw

    def versions():
        view = c.get(API).json()
        return dict(version=view["version"], profileVersion=view["profileVersion"])

    job = dict(
        company="Sample",
        title="Backend intern",
        application_url="https://sample.invalid/intern",
        work_mode="remote",
    )
    payload = dict(
        version=versions()["version"], batch=dict(source="manual", board="campus", jobs=[job])
    )
    payload["confirm"] = c.post(API + "/sources", json=payload).json()["fingerprint"]
    completed = c.post(API + "/jobs/discovery", json=payload)
    assert completed.is_success and completed.json()["status"] == "done"
    key = legacy_key(job)
    saved = c.put(API + "/bookmark", json=dict(**versions(), key=key, saved=True))
    assert saved.is_success and saved.json()["saved"]
    draft = dict(version=versions()["version"], key=key, kind="cover")
    preview = c.post(API + "/desk", json=draft)
    assert preview.is_success, preview.status_code
    kept = c.post(API + "/desk", json=dict(draft, action="keep", binding=preview.json()["binding"]))
    assert kept.is_success, kept.status_code
    return path, key, completed.json()["id"]


def durable(c, engine, key, job):
    from app.repositories.planning import PlanningState
    from sqlalchemy import select

    assert key in c.get(API).json()["saved"]
    assert c.get(API + "/desk").json()["items"][0]["company"] == "Sample"
    assert c.get(API + "/jobs/" + job).json()["status"] == "done"
    assert "Jaipur" in c.get("/api/v2/preferences").text
    with engine.connect() as connection:
        rows = dict(connection.execute(select(PlanningState.id, PlanningState.data)).all())
    local = rows["operator"]["workbench"]
    assert len(local["calendar"]) == 1 and len(local["drafts"]) == 1
    assert rows["operator"]["planning_stopped"] is True
    return rows


def account(bootstrap, folder, port):
    import psycopg
    from app.dashboard.personal import NAME, PURPOSE, ROLE
    from psycopg import sql
    from sqlalchemy.engine import make_url

    url = make_url(bootstrap)
    assert url.username == "phase0_test" and url.host == "127.0.0.1" and url.port == port
    with psycopg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=port,
        dbname="careerpilot_test",
        connect_timeout=4,
        autocommit=True,
    ) as db:
        assert Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() == folder / "data"
        assert (
            db.execute(
                "select shobj_description(oid,'pg_database') from pg_database "
                "where datname=current_database()"
            ).fetchone()[0]
            == "careerpilot-phase0-disposable"
        )
        pwd = secrets.token_hex(24)
        db.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(ROLE), sql.Literal(pwd)
            )
        )
        db.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(NAME), sql.Identifier(ROLE)
            )
        )
        db.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(NAME), sql.Literal(PURPOSE)
            )
        )
    path = folder / "disposable.pass"
    with path.open("x", encoding="ascii") as f:
        f.write(f"127.0.0.1:{port}:{NAME}:{ROLE}:{pwd}\n")
    return path


def run(private, folder, blocked, extension, ocr):
    from app.dashboard import personal
    from playwright.sync_api import expect
    from sqlalchemy import text

    port = 45544
    root = folder / "personal-v1"
    assert (
        not root.exists() and folder.parent == private and folder.name.startswith("personal-check-")
    )
    with cluster(folder, port) as admin:
        secret = account(admin, folder, port)
        with database(port, secret) as engine:
            expand = personal.expand

            def interrupt(c):
                expand(c)
                raise InterruptedError

            with patch.object(personal, "expand", interrupt):
                try:
                    personal.prepare(engine, root)
                    raise AssertionError("missed interruption")
                except InterruptedError:
                    pass
            with engine.connect() as c:
                assert not c.scalar(text("SELECT to_regclass('dashboard_local.planning_state')"))
            user = personal.prepare(engine, root)
            assert personal.prepare(engine, root) == user
            print("All five migration chains atomically replayed", flush=True)
            try:
                personal.prepare(engine, folder / "other")
                raise AssertionError("wrong tree opened")
            except PermissionError:
                pass
        previous = None
        for launch in range(3):
            with (
                database(port, secret) as engine,
                personal.open_workspace(engine, root) as (host, token),
            ):
                if previous:
                    with client(host, previous) as stale:
                        assert stale.get(API).status_code == 401
                previous = token
                with client(host, token) as c:
                    if not launch:
                        path, key, job = populate(c)
                        raw = c.get(path).content
                        assert raw.startswith(b"PK")
                        status = c.get(API).json()
                        ask = dict(
                            thread="local-personal-scope",
                            operation=secrets.token_hex(16),
                            text="My profile",
                            version=status["version"],
                            profileVersion=status["profileVersion"],
                        )
                        r = c.post(API + "/assistant", json=ask)
                        assert r.is_success, r.status_code
                        receipt = r.json()
                        assert not receipt["external_action"]
                        reminder = dict(
                            version=c.get(API).json()["version"],
                            title="Revisit",
                            kind="review",
                            excerpt="Review private shortlist",
                        )
                        assert c.post(API + "/reminders", json=reminder).is_success
                        print("Empty workspace, profile, private DOCX, chat, reminder", flush=True)
                    current = durable(c, engine, key, job)
                    if not launch:
                        original = current
                    assert original == current
                    if launch == 2:
                        here = c.get(API).json()
                        params = dict(
                            action="label",
                            spec=dict(preferred=["Backend"]),
                            key=key,
                            value=1,
                            profileVersion=here["profileVersion"] + 1,
                            version=here["version"],
                        )
                        route = API + "/ranking/experiment"
                        assert c.post(route, json=params).status_code == 422
                        assert c.post(route, json=dict(params, consent=True)).status_code == 409
                    assert c.get(API + "/health").json()["ready"]
                    assert c.get(path).content == raw
                    view = c.get("/api/v2/profile").json()
                    assert view["timezone"] == "Asia/Kolkata"
                    assert any(
                        f["kind"] == "skill" and f["status"] == "confirmed" for f in view["facts"]
                    )
                    if not launch:
                        initial_view = view
                    assert view == initial_view
                    assert c.get(API + "/assistant").json()["turns"][0]["id"] == receipt["id"]
                    assert c.post(API + "/assistant", json=ask).json() == receipt
                    assert len(c.get(API + "/assistant").json()["turns"]) == 1
                    assert c.post("/login", json={"token": token}).status_code in (401, 403)
                with window(
                    host, token, blocked, headless=True, extension=extension and launch == 2
                ) as page:
                    assert page.locator("html").get_attribute("data-personal") == "yes"
                    expect(
                        page.get_by_label("Search local opportunities", exact=True)
                    ).to_be_visible()
                    if launch == 2:
                        # Search intentionally writes private history. Keep both restart
                        # comparisons unchanged and exercise new searches afterwards.
                        if os.getenv("CAREERPILOT_LOCAL_MINILM") == "1":
                            check_matching(page)
                        check_trial(page)
                        check_repository(page, host)
                        check_advice(page, host)
                        if ocr:
                            check_scan(page, host)
                    page.goto("http://127.0.0.1:8022/v2/#/settings")
                    expect(page.get_by_text("Your records are saved", exact=False)).to_be_visible()
                    expect(
                        page.get_by_role("button", name="Download private diagnostics")
                    ).to_be_visible()
                print("Application instance", launch + 1, "passed", flush=True)
        assert not blocked


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--extension", action="store_true")
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--models", action="store_true", help="Verify preinstalled MiniLM assets")
    parser.add_argument(
        "--browsers", type=Path, help="Reviewed offline Playwright cache for a clean-room test"
    )
    args = parser.parse_args()
    private = environment()
    if args.browsers is not None:
        cache = args.browsers
        if not cache.is_absolute() or cache.resolve() != cache or not cache.is_dir():
            parser.error("Use the absolute directory of a reviewed local browser cache")
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(cache)
    blocked = []
    offline(blocked)
    if args.models:
        from app.intelligence.semantic import ROOT, verified_assets

        verified_assets(ROOT / "private/models/minilm")
        os.environ["CAREERPILOT_LOCAL_MINILM"] = "1"
    with TemporaryDirectory(dir=private, prefix="personal-check-") as name:
        run(private, Path(name).resolve(), blocked, args.extension, args.ocr)
    assert not Path(name).exists()
    print("Removed test installation, external attempts", len(blocked))


if __name__ == "__main__":
    main()
