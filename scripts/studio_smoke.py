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
            "Implemented PDF text extraction and evaluated "
            "the team’s NLP summarizer on 100 held-out documents",
        ),
        (6, "Prototype", "Implemented FastAPI endpoints and PostgreSQL indexes"),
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


def run(private, width, ext):
    from app.workbench.samples import catalogue
    from playwright.sync_api import sync_playwright

    folder = private / "v2-r8" / "screens-a"
    assert folder.resolve().parent.parent == private
    folder.mkdir(parents=True, exist_ok=True)
    network = []
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, network, 45481 + i, "studio" + str(i)))
            for i in range(2)
        ]
        host, tokens, apps = host_for(stack, targets, catalogue(), network)
        c, other = [stack.enter_context(client(host, t)) for t in tokens]
        for user in (c, other):
            user.post("/api/v2/profile", json=dict(mode="blank")).raise_for_status()
        stack.enter_context(serving(host))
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
        assert not errors
        ctx.close()
        browser.close()
    assert network == []
    print(width, "external attempts", len(network))


def main():
    private = initialize()
    for width, ext in [(1440, "pdf"), (390, "docx")]:
        run(private, width, ext)


if __name__ == "__main__":
    main()
