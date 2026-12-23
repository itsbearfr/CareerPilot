"""Fictional member sessions only. No production settings, jobs or transports."""

import socket
from contextlib import ExitStack
from io import BytesIO
from unittest.mock import patch

import httpx
from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, client, serving
from matching_smoke import NOW, application
from outreach_smoke import context, isolated, outside

LIB = API + "/studio/library"


def sample(suffix="pdf", extra=False):
    buf = BytesIO()
    lines = [
        "Ana Example",
        "Skills",
        "Pythn, SQL, FastAPI, Redis",
        "Projects",
        "Document lab",
        "Query lab",
        "Garden planner",
    ]
    if suffix == "pdf":
        from reportlab.pdfgen.canvas import Canvas

        doc = Canvas(buf, invariant=1)
        for i, line in enumerate(lines):
            doc.drawString(42, 790 - 22 * i, line)
        if extra:
            doc.drawString(42, 500, "Other pursuits")
            doc.drawString(310, 500, "Column two")
            doc.drawString(310, 478, "continued text")
            doc.linkURL("https://example.invalid/work", (42, 486, 152, 515))
            doc.showPage()
            doc.showPage()
        doc.save()
    else:
        from docx import Document

        doc = Document()
        for line in lines:
            doc.add_paragraph(line)
        if extra:
            cells = doc.add_table(rows=1, cols=2).rows[0].cells
            cells[0].text = "Other pursuits"
            cells[1].text = "Column two\ncontinued text"
        doc.save(buf)
    return buf.getvalue()


def host_for(stack, targets, rows, network):
    from app.dashboard.ownership import namespace

    host, tokens = application(stack, targets, rows)
    deny = outside(network)
    original = socket.socket.connect

    def restricted(sock, address):
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            deny()
        return original(sock, address)

    stack.enter_context(patch.object(socket.socket, "connect", restricted))
    stack.enter_context(patch.object(httpx.HTTPTransport, "handle_request", deny))
    stack.enter_context(patch("app.browser.passive.public_addresses", deny))
    stack.enter_context(patch("app.workbench.review.clock", return_value=NOW))
    stack.enter_context(patch("app.workbench.library.clock", return_value=NOW))
    apps = [host.products[namespace(t[1])] for t in targets]
    for app in apps:
        app.state.assistant.outreach_command = deny
        assert not getattr(app.state, "outreach_rehearsal", None)
    return host, tokens, apps


def check(page, folder, label):
    region = page.locator(".library")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    violations = region.evaluate(
        """async el=>(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])"""
    )
    assert not violations, violations
    page.screenshot(path=folder / (label + ".png"), full_page=True)


def upload(c, raw, ext):
    result = c.post(LIB + "/inspect", content=raw, headers={"X-Document-Name": "example." + ext})
    result.raise_for_status()
    return result.json()


def facts(page, c, other, ext, folder):
    from app.profiles.schemas import View
    from app.workbench.common import confirmed
    from playwright.sync_api import expect

    before = c.get("/api/v2/profile").json()
    page.goto(ORIGIN + "/v2/#/studio")
    page.get_by_label("Inspect a CV").set_input_files(
        dict(name="example." + ext, mimeType="application/octet-stream", buffer=sample(ext))
    )
    expect(page.get_by_text("Inspection ready.", exact=False)).to_be_visible(timeout=30000)
    assert c.get("/api/v2/profile").json() == before
    source = c.get(LIB).json()["sources"][0]
    expected = [
        "Ana Example",
        "Pythn",
        "SQL",
        "FastAPI",
        "Redis",
        "Document lab",
        "Query lab",
        "Garden planner",
    ]
    assert [r["value"] for r in source["proposals"]] == expected
    for i, (row, n) in enumerate(zip(source["proposals"], [1, 3, 3, 3, 3, 5, 6, 7], strict=True)):
        span = source["pages"][row["span"]]
        assert expected[i] in span["text"]
        assert span["reference"] == ("page 1" if ext == "pdf" else f"paragraph {n}")
    assert other.get(LIB).json()["sources"] == []
    assert (
        other.get("/api/product/assistant/download/" + source["source"] + "/original").status_code
        >= 400
    )
    form = page.locator("form fieldset")
    form.nth(1).get_by_label("Fact text").fill("Python")
    for idx, scope, action in [
        (
            5,
            "Team project",
            "I implemented PDF text extraction and evaluated "
            "the team’s NLP summarizer on 100 held-out documents",
        ),
        (6, "Prototype", "I implemented FastAPI endpoints and PostgreSQL indexes"),
        (7, "Solo project", "Designed a garden planner"),
    ]:
        item = form.nth(idx)
        item.get_by_label("Scope or attribution").fill(scope)
        item.get_by_label("My contribution", exact=True).fill(action)
    item = form.nth(6)
    item.get_by_label("Record a measurement").check()
    for label, value in zip(
        [
            "Measurement and statistic",
            "Before",
            "After",
            "Unit",
            "Environment",
            "Sample size and denominator",
        ],
        ["Median query time", "120", "80", "ms", "a local benchmark", "10,000 synthetic records"],
        strict=True,
    ):
        item.get_by_label(label, exact=True).fill(value)
    for i in (0, 1, 2, 3, 5, 6, 7):
        form.nth(i).get_by_label("I confirm", exact=False).check()
    page.get_by_label("I reviewed the original", exact=False).check()
    check(page, folder, ext + "-inspect")
    page.get_by_role("button", name="Save evidence revision").click()
    expect(page.get_by_text("Revision saved.", exact=False)).to_be_visible(timeout=15000)
    now = c.get(LIB).json()
    assert len(confirmed(View.model_validate(now["profile"]))) == 7
    assert now["profile"]["facts"][4]["status"] == "proposed"
    assert now["profile"]["facts"][1]["value"] == "Python"
    assert now["profile"]["revision"] == before["revision"] + 1
    assert (
        other.get("/api/product/assistant/download/" + source["source"] + "/original").status_code
        >= 400
    )
    extra = upload(c, sample(ext, True), ext)
    if ext == "pdf":
        assert extra["warnings"] and extra["pages"][-1] == dict(
            reference="page 1 link", text="https://example.invalid/work"
        )
    else:
        assert extra["pages"][-1]["reference"] == "table 1 row 1"
    text = " ".join(p["text"] for p in extra["pages"])
    assert all(s in text for s in ("Other pursuits", "Column two", "continued text"))
    print(
        ext,
        "8/8 proposal values and locations, 7 confirmed, 1 pending, layout checks passed",
        flush=True,
    )
    check(page, folder, ext + "-history")


def tailor(page, c, rows, folder, width):
    from app.opportunities.identity import legacy_key
    from board_smoke import read
    from conversation_smoke import COMPARE, FIND
    from playwright.sync_api import expect

    page.goto(ORIGIN + "/v2/")
    page.get_by_label("Search local opportunities", exact=True).fill(FIND)
    page.get_by_role("button", name="Ask assistant", exact=True).click()
    box = page.get_by_role("dialog", name="Local assistant")
    expect(box.locator(".question").last).to_have_text(FIND)
    for q in (COMPARE, "Prepare a CV for the second"):
        prompt = box.get_by_label("Ask local assistant", exact=True)
        expect(box.get_by_text("Updating conversation…", exact=False)).to_have_count(0)
        prompt.fill(q)
        prompt.press("Enter")
        expect(box.locator(".question").last).to_have_text(q)
    link = box.get_by_role("link", name="Open in Résumé Studio").last
    expect(link).to_be_visible()
    turns = read(c, "/assistant")["turns"]
    key = turns[-1]["context"]["key"]
    assert key == turns[0]["roleKeys"][1]
    rows.reverse()
    link.click()
    panel = page.locator(".tailor")
    selected = next(j for j in rows if legacy_key(j) == key)
    expect(panel.locator("h3").first).to_contain_text(selected["company"])

    def button(name):
        return panel.get_by_role("button", name=name, exact=True)

    for i, (preset, project) in enumerate([("ai", "Document lab"), ("backend", "Query lab")]):
        job = next(j for j in rows if j["external_id"] == str(101 + i))
        if legacy_key(job) != key or i:
            page.goto(ORIGIN + "/v2/#/studio?key=" + legacy_key(job))
        expect(panel.locator("h3").first).to_contain_text(job["company"])
        panel.get_by_label("Role preset").select_option(preset)
        button("Start from selected role").click()
        expect(panel.locator(".proof .project").first).to_contain_text(project)
        item = panel.locator(".decision").filter(has_text=project).first
        item.get_by_role("button", name="Accept", exact=True).click()
        item.get_by_role("button", name="Edit", exact=True).click()
        button("Undo").click()
        expect(item).to_contain_text("Accepted")
        button("Reject").first.click()
        if i:
            item.get_by_role("button", name="Edit", exact=True).click()
        button("Check preview").click()
        expect(panel.get_by_text("Preview checked", exact=False)).to_be_visible()
        expect(panel.get_by_text("Redis · required · missing", exact=False)).to_be_visible()
        button("Save version").click()
        expect(panel.get_by_text("Saved version " + str(i + 1), exact=True)).to_be_visible()
        check(page, folder, f"{width}-{preset}")
    print(width, "compare second, reorder, AI and SDE reviews passed", flush=True)


def prepare_roles(c):
    from board_smoke import read

    v = read(c, "/studio/library")["profile"]
    res = c.post(
        LIB + "/review",
        json=dict(
            expected_version=v["version"],
            entries=[
                dict(kind=kind, value=value, decision="confirm")
                for kind, value in [
                    ("graduation_year", "2028"),
                    ("residence_country", "India"),
                    ("work_permission", "India"),
                ]
            ],
        ),
    )
    res.raise_for_status()


def downloads(page, c, folder, n, width):
    from hashlib import sha256

    from playwright.sync_api import expect
    from verify_studio import verify

    box = page.locator(".tailor .copies")
    box.get_by_role("button", name="Export reviewed version").click()
    expect(box.get_by_text("Files ready", exact=False)).to_be_visible(timeout=20000)
    manifest = next(r for r in c.get(API + "/studio/export").json()["versions"] if r["number"] == n)
    payload = {}
    for fmt, meta in manifest["files"].items():
        with page.expect_download() as info:
            box.get_by_role("button", name="Download " + fmt.upper(), exact=True).click()
        path = folder / f"{width}-{n}.{fmt}"
        info.value.save_as(path)
        payload[fmt] = path.read_bytes()
        assert sha256(payload[fmt]).hexdigest() == meta["sha256"]
    stored = c.post(
        API + "/studio/draft", json=dict(action="reopen", previous=manifest["version"])
    ).json()
    assert verify(stored["page"]["blocks"], payload) == 1
    assert page.get_by_label("Plain text in reading order").input_value() == payload["txt"].decode()
    print(width, n, "all four downloads and preview match", flush=True)


def archive(c, target, rows):
    from uuid import uuid4

    from app.opportunities.identity import legacy_key
    from board_smoke import read
    from outreach_smoke import employer, pdf, post
    from sqlalchemy.orm import Session

    v = read(c, "/studio/library")["profile"]
    raw = pdf("Example second CV")
    res = c.post(
        "/api/v2/resumes",
        params=dict(expected_version=v["version"]),
        content=raw,
        headers={"X-Document-Name": "example.pdf", "Content-Type": "application/octet-stream"},
    )
    res.raise_for_status()
    doc = res.json()["resumes"][1]
    assert doc["version"] == 2
    with Session(target[0]) as s, s.begin():
        for row in rows:
            employer(s, row, row["external_id"])
    args = dict(key=legacy_key(rows[0]), document=doc["sha256"])
    draft = post(c, **args)
    record = post(c, **args, action="save", binding=draft["binding"], operation=str(uuid4()))
    assert record["attachment"]["version"] == 2
    return record, raw


def confirm_history(c, other, prior, rows):
    from uuid import uuid4

    from app.opportunities.identity import legacy_key
    from board_smoke import read
    from outreach_smoke import post

    original, raw = prior
    book = c.get(API + "/studio/export").json()
    assert other.get(API + "/studio/export").json() == dict(versions=[], attachments=[])
    exported = next(r for r in book["versions"] if r["number"] == 2)
    assert other.get(API + "/studio/export/" + exported["version"] + "/pdf").status_code == 409
    original_id = original["attachment"]["sha256"]
    assert c.get("/api/product/assistant/download/" + original_id + "/original").content == raw
    role = next(j for j in rows if legacy_key(j) != original["roleKey"])
    args = dict(key=legacy_key(role), document=exported["files"]["pdf"]["sha256"])
    draft = post(c, **args)
    assert not draft["simulation"] and draft["permission"] == "none"
    changed = post(c, **args, action="save", binding=draft["binding"], operation=str(uuid4()))
    assert changed["attachment"]["version"] == exported["cv"] and "approval" not in changed
    history = read(c, "/outreach")["items"]
    old = next(r for r in history if r["key"] == original["key"])
    assert old["binding"] == original["binding"] and old["attachment"] == original["attachment"]
    print("Existing review unchanged at CV v2. Separate draft only", flush=True)


def restart(apps, host, token, rows, browser, network, width, folder):
    from playwright.sync_api import expect

    with client(host, token) as c:
        versions = c.get(API + "/studio/draft").json()
        assert len(versions) == 2 and versions[0]["revision"] == versions[1]["revision"]
        ctx = context(browser, token, width, network)
        ctx.add_init_script(
            "localStorage.setItem('aurora:theme','" + ("light" if width > 600 else "dark") + "')"
        )
        page = ctx.new_page()
        page.goto(ORIGIN + "/v2/#/studio")
        page.locator(".tailor").get_by_text("Saved versions", exact=False).click()
        for n, expected in [(1, "Document lab"), (2, "Query lab")]:
            page.get_by_text("Open version " + str(n), exact=False).click()
            expect(page.locator(".proof .project").first).to_contain_text(expected)
            expect(page.locator(".tailor [role=alert]")).to_have_count(0)
            downloads(page, c, folder, n, width)
            if n == 2:
                for zoom in (1.25, 1.5, 2):
                    page.set_viewport_size(dict(width=round(1440 / zoom), height=800))
                    page.evaluate("document.body.offsetHeight")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.set_viewport_size(dict(width=width, height=890))
                button = page.get_by_role("button", name="Project down", exact=True).first
                button.press("Enter")
                expect(
                    page.locator(".decision strong").filter(has_text="Document lab").first
                ).to_be_visible()
                page.get_by_role("button", name="Undo", exact=True).click()
                page.get_by_role("button", name="Check preview", exact=True).click()
                expect(page.get_by_text("Preview checked", exact=False)).to_be_visible()
                check(page, folder, f"{width}-opposite")
        ctx.close()
    print(width, "restart and independent versions passed", flush=True)


def switch_accounts(browser, host, tokens, targets, width, network):
    from playwright.sync_api import expect

    ctx = context(browser, tokens[0], width, network)
    page = ctx.new_page()
    page.goto(ORIGIN + "/v2/#/studio")
    expect(page.get_by_text("Evidence library", exact=True)).to_be_visible()

    def switched(route):
        buffered = route.fetch()
        assert buffered.status == 200
        ctx.add_cookies(
            [dict(name="cp_local", value=tokens[1], url=ORIGIN, httpOnly=True, sameSite="Strict")]
        )
        route.fulfill(response=buffered)

    page.route(ORIGIN + LIB, switched, times=1)
    page.reload()
    expect(page.locator("body")).to_contain_text("session expired")
    expect(page.locator("body")).not_to_contain_text("Document lab")
    page.reload()
    expect(page.get_by_text("Evidence library", exact=True)).to_be_visible()
    expect(page.locator("body")).not_to_contain_text("Document lab")
    host.accounts.memberships.remove(targets[1][1])
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("body")).to_contain_text("session expired")
    ctx.close()
    print("Buffered library response withheld after switch. Revocation passed.", flush=True)


def run(private, width, ext):
    from benchmark_ingestion import evidence_root
    from playwright.sync_api import sync_playwright
    from studio_cases import roles

    folder = evidence_root(private, "v2-r8") / "screens-c"
    assert folder.resolve().parent.parent == private
    folder.mkdir(parents=True, exist_ok=True)
    network = []
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, network, 45481 + i, "studio" + str(i)))
            for i in range(2)
        ]
        rows = roles()
        for row in rows:
            row.update(route="email", accepts_enquiries=True)
        host, tokens, apps = host_for(stack, targets, rows, network)
        c, other = [stack.enter_context(client(host, t)) for t in tokens]
        for user in (c, other):
            user.post("/api/v2/profile", json=dict(mode="blank")).raise_for_status()
        server = ExitStack()
        stack.enter_context(server)
        server.enter_context(serving(host))
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ]
        )
        ctx = context(browser, tokens[0], width, network)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("page"))
        facts(page, c, other, ext, folder)
        prepare_roles(c)
        prior = archive(c, targets[0], rows)
        tailor(page, c, rows, folder, width)
        assert not errors
        ctx.close()
        server.close()
        with ExitStack() as again:
            host, tokens, apps = host_for(again, targets, rows, network)
            again.enter_context(serving(host))
            restart(apps, host, tokens[0], rows, browser, network, width, folder)
            with client(host, tokens[0]) as member, client(host, tokens[1]) as foreign:
                confirm_history(member, foreign, prior, rows)
            switch_accounts(browser, host, tokens, targets, width, network)
        browser.close()
    assert network == []
    print(width, "external attempts", len(network))


def session(private, seconds, rollback=False):
    """Start from the synthetic student. No credential, port or file supplied by the caller."""
    import os

    from board_smoke import read
    from conversation_smoke import FIND
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import expect, sync_playwright
    from studio_cases import roles

    network = []
    with ExitStack() as stack:
        target = stack.enter_context(isolated(private, network, 45481, "studiodemo"))
        rows = roles()
        for row in rows:
            row.update(route="email", accepts_enquiries=True)
        host, tokens, _ = host_for(stack, [target], rows, network)
        c = stack.enter_context(client(host, tokens[0]))
        first = c.post("/api/v2/profile", json=dict(mode="blank")).json()
        source = upload(c, sample(), "pdf")
        entries = []
        from studio_cases import inputs

        facts, notes = inputs()
        projects = [f for f in facts if f.project]
        for i, r in enumerate(source["proposals"]):
            item = dict(kind=r["kind"], span=r["span"], value=r["value"], decision="confirm")
            if i == 1:
                item.update(value="Python")
            if i == 4:
                item.update(decision="propose")
            if i >= 5:
                project = projects[i - 5]
                note = notes[project.id]
                item.update(
                    scope=note["scope"],
                    metric=note["metric"],
                    teamTools=note["teamTools"],
                    contribution=project.project.contributions,
                )
            entries.append(item)
        c.post(
            LIB + "/review",
            json=dict(
                source=source["source"],
                approveBase=True,
                expected_version=first["version"],
                entries=entries,
            ),
        ).raise_for_status()
        prepare_roles(c)
        archive(c, target, rows)
        if rollback:
            os.environ["CAREERPILOT_AURORA_STUDIO"] = "0"
            assert c.get(LIB).status_code == 404
            assert c.get(API + "/studio/draft").status_code == 404
            from app.opportunities.identity import legacy_key

            c.post(
                API + "/studio",
                json=dict(key=legacy_key(rows[0]), version=read(c)["version"], template="ai"),
            ).raise_for_status()
            print("Rollback verified. Manual Studio available. Disposable workspace closed.")
            return
        stack.enter_context(serving(host))
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            headless=False,
            executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        ctx = context(browser, tokens[0], 1440, network)
        page = ctx.new_page()
        page.goto(ORIGIN + "/v2/")
        prompt = page.get_by_label("Search local opportunities", exact=True)
        expect(prompt).to_be_visible()
        prompt.fill(FIND)
        print(
            "Fictional student ready. Choose Ask assistant. Close this window to discard.",
            flush=True,
        )
        try:
            page.wait_for_event("close", timeout=seconds * 1000)
        except PlaywrightTimeout:
            pass
        finally:
            ctx.close()
            browser.close()
    assert not network
    print("Demo closed. External attempts", len(network))


def main():
    import argparse

    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--rollback", action="store_true")
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 900:
        parser.error("Choose 10 to 900 seconds")
    private = initialize()
    if args.demo or args.rollback:
        return session(private, args.seconds, args.rollback)
    for width, ext in [(1440, "pdf"), (390, "docx")]:
        run(private, width, ext)


if __name__ == "__main__":
    main()
