"""Offline R4A browser, restart, ownership and end-to-end measurement checks."""

import json
import multiprocessing
import secrets
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
from benchmark_ingestion import ROOT, database, initialize, measured

ORIGIN = "http://127.0.0.1:8022"
API = "/api/v2/aurora"
COMPANY = "Synthetic Lab"
TITLE = "Python Backend Internship"


def listing(index):
    return dict(
        id=index,
        title=TITLE + " " + str(index),
        absolute_url=f"https://job-boards.greenhouse.io/lab/jobs/{index}",
        content="<strong>Python</strong> engineering <script>unsafe()</script>",
    )


class Recording:
    def __init__(self):
        self.calls = []
        self.rows = [listing(1)]
        self.clock = time.time()
        self.fail = False
        self.wait = threading.Event()
        self.wait.set()

    def __call__(self, request):
        assert request.method == "GET" and not request.content
        assert set(request.headers) <= {"host", "accept-encoding"}
        assert request.url.host == "boards-api.greenhouse.io"
        self.calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        assert request.url.path == "/v1/boards/lab/jobs" and request.url.params["content"] == "true"
        assert self.wait.wait(18)
        if self.fail:
            return httpx.Response(429, headers={"Retry-After": "120"})
        return httpx.Response(200, json={"jobs": self.rows, "meta": {"total": len(self.rows)}})


def provision(engine):
    from alembic import command
    from alembic.config import Config
    from app.profiles.database import upgrade

    for ini in ("browser_alembic.ini", "outreach_alembic.ini", "pilot_alembic.ini"):
        command.upgrade(Config(str(ROOT / ini)), "head")
    upgrade(engine)


def host_for(targets, tokens, tapes):
    from app.browser import passive
    from app.core.config import SourceConfig
    from app.dashboard.api import create_dashboard
    from app.dashboard.ownership import WorkspaceHost
    from app.workbench.accounts import Accounts
    from app.workbench.boards import BoardAccess

    def block(*args, **kwargs):
        raise AssertionError("No external transport permitted")

    passive.public_addresses = block
    httpx.HTTPTransport.handle_request = block
    owners = [t[1] for t in targets]
    accounts = Accounts(dict(zip(tokens, owners, strict=True)).get, set(owners), enabled=True)
    products = []
    for (engine, owner, folder), tape in zip(targets, tapes, strict=True):
        configs = [SourceConfig(adapter="greenhouse", id="lab", board="lab", company=COMPANY)]
        access = BoardAccess.recorded(configs, tape, clock=lambda t=tape: t.clock)
        products.append(
            create_dashboard(
                engine,
                secrets.token_urlsafe(36),
                port=8022,
                accounts=accounts,
                principal=owner,
                storage_root=folder / "documents",
                profiles_enabled=True,
                aurora_enabled=True,
                aurora_connected=True,
                catalog=[],
                boards=access,
            )
        )
    return WorkspaceHost(accounts, products)


def client(host, token):
    from fastapi.testclient import TestClient

    return TestClient(
        host, base_url=ORIGIN, headers={"Origin": ORIGIN}, cookies={"cp_local": token}
    )


def read(c, path=""):
    r = c.get(API + path)
    assert r.is_success, r.status_code
    return r.json()


def refresh(c):
    r = c.post(API + "/boards/refresh", json={"operation": str(uuid4()), "source": "lab"})
    assert r.is_success, r.status_code
    return r.json()


@contextmanager
def serving(host):
    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(host, host="127.0.0.1", port=8022, access_log=False, log_level="warning")
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        timeout = time.monotonic() + 25
        while not server.started:
            if not worker.is_alive() or time.monotonic() > timeout:
                raise RuntimeError("startup")
            time.sleep(0.05)
        yield
    finally:
        server.should_exit = True
        worker.join(15)
        assert not worker.is_alive()


def journey(browser, token, tape, folder, index, width, theme):
    from playwright.sync_api import expect

    height = 844 if width == 390 else 980
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        service_workers="block",
        color_scheme=theme,
        reduced_motion="reduce",
        has_touch=width == 390,
    )
    ctx.add_cookies(
        [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
    )
    ctx.add_init_script("localStorage.setItem('aurora:theme'," + json.dumps(theme) + ")")
    blocked = []

    def guard(route):
        if not route.request.url.startswith(ORIGIN + "/"):
            blocked.append(True)
            return route.abort()
        route.continue_()

    ctx.route("**/*", guard)
    ctx.add_init_script(path=ROOT / "frontend/node_modules/axe-core/axe.min.js")
    page = ctx.new_page()
    page.set_default_timeout(12000)
    page.on("pageerror", lambda _: blocked.append(True))

    def capture(step):
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        assert page.evaluate("document.documentElement.dataset.theme") == theme
        if step != "saved":
            violations = page.evaluate("""async () => {
                const result=await window.axe.run(document.querySelector('.board-panel'))
                return result.violations.map(v=>[v.id,v.impact,v.nodes.map(n=>n.target)])
            }""")
            assert not violations, violations
        page.screenshot(
            path=folder / f"{width}-{theme}-{step}.png", full_page=True, animations="disabled"
        )

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def open_sources():
        heading = page.locator(".board-panel > summary")
        heading.focus()
        expect(heading).to_be_focused()
        heading.press("Enter")
        select = page.locator(".board-info select")
        expect(select).to_be_visible()
        page.keyboard.press("Tab")
        expect(select).to_be_focused()
        select.select_option("lab")

    before = len(tape.calls)
    tape.rows = [listing(index)]
    tape.clock += 180
    tape.fail = False
    page.goto(ORIGIN + "/v2/#/discover")
    open_sources()
    if index == 1:
        expect(page.locator(".board-info")).to_contain_text("never checked")
        follow = page.locator("summary").filter(has_text="Watchlist and source review")
        follow.click()
        page.get_by_label("Company name", exact=True).fill(COMPANY)
        button("Watch company").click()
        expect(button("Stop watching")).to_be_visible()
        follow.click()
    trigger = button("Refresh now")
    expect(trigger).to_be_enabled()
    trigger.focus()
    expect(trigger).to_be_focused()
    capture("sources")
    assert len(tape.calls) == before
    started = time.perf_counter()
    trigger.press("Enter")
    target = TITLE + " " + str(index)
    save = button("Save " + target + " at " + COMPANY)
    expect(save).to_be_visible()
    elapsed = round(time.perf_counter() - started, 4)
    panel = page.locator(".board-panel")
    expect(panel.locator("[role=status][aria-live=polite]").first).to_contain_text("succeeded")
    expect(panel).to_contain_text("1 inserted")
    expect(panel.locator(".notices")).to_contain_text(f"{index} recent")
    expect(trigger).to_be_disabled()
    capture("success")
    panel.locator("summary").first.click()
    term = page.get_by_label("Search opportunities", exact=True)
    term.fill(target)
    expect(save).to_be_visible()
    save.click()
    saved = button("Unsave " + target + " at " + COMPANY)
    expect(saved).to_have_attribute("aria-pressed", "true")
    page.reload()
    expect(saved).to_be_visible()
    capture("saved")
    if index == 1:
        page.keyboard.press("Alt+j")
        question = page.get_by_label("Ask local assistant", exact=True)
        question.fill("Find Python internships")
        button("Ask question").click()
        expect(page.get_by_label("Messages", exact=True)).to_contain_text(target)
        button("Close assistant").click()
    assert len(tape.calls) == before + 2
    tape.clock += 61
    tape.fail = True
    tape.wait.clear()
    open_sources()
    expect(trigger).to_be_enabled()
    try:
        trigger.click()
        expect(button("Cancel refresh")).to_be_visible()
        expect(panel.locator("[role=status][aria-live=polite]").first).to_contain_text(
            "Earlier results"
        )
        expect(saved).to_be_visible()
    finally:
        tape.wait.set()
    expect(panel.get_by_role("alert")).to_contain_text("Rate limited")
    expect(saved).to_be_visible()
    capture("failure")
    assert len(tape.calls) == before + 4 and not blocked
    ctx.close()
    print("Browser", width, theme, "refresh to visible", elapsed, flush=True)


def restarted(url, folder, owner, keys):
    initialize()
    from app.workbench.accounts import Principal
    from sqlalchemy import create_engine, text

    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as c:
            assert engine.url.host == "127.0.0.1" and engine.url.port == 45461
            assert Path(c.scalar(text("show data_directory"))).resolve() == folder / "data"
            assert (
                c.scalar(
                    text(
                        "select shobj_description(oid,'pg_database') "
                        "from pg_database where datname=current_database()"
                    )
                )
                == "careerpilot-phase0-disposable"
            )
        token = secrets.token_urlsafe(36)
        tape = Recording()
        host = host_for([(engine, Principal(*owner), folder)], [token], [tape])
        with client(host, token) as c:
            assert read(c)["saved"] == keys
            assert len(read(c, "/boards")["notifications"]) == 4 and not tape.calls
            tape.clock += 3600
            result = refresh(c)
            assert result["unchanged"] == 1 and not result["newAlerts"] and len(tape.calls) == 2
            assert read(c)["saved"] == keys and len(read(c, "/boards")["notifications"]) == 4
    finally:
        engine.dispose()


def measure_boards(c, engine, tape):
    """Keep HTTP and real adapter work separate from the R3 core benchmark."""
    from functools import wraps
    from unittest.mock import patch

    from app.adapters import greenhouse
    from app.adapters.board_refresh import BoardRead
    from app.repositories.jobs import JobRepository
    from app.workbench import boards

    def timed(fn, label):
        @wraps(fn)
        def run(*args, **kwargs):
            start = time.perf_counter()
            value = fn(*args, **kwargs)
            phases[label] = round(time.perf_counter() - start, 5)
            return value

        return run

    prior = 0
    for size in (1, 500, 500, 5000, 5000, 10000, 10000):
        tape.clock += 61
        tape.rows = [dict(listing(i + 1), content="Python") for i in range(size)]
        phases = {}
        with ExitStack() as hooks:
            for cls, name in (
                (greenhouse, "normalize"),
                (BoardRead, "fetch"),
                (JobRepository, "upsert"),
                (boards, "observe"),
            ):
                hooks.enter_context(patch.object(cls, name, timed(getattr(cls, name), name)))
            result, metrics = measured(engine, lambda: refresh(c))
        assert result["status"] == "succeeded"
        assert result["inserted"] == result["newAlerts"] == size - prior
        assert result["existing"] == result["unchanged"] == prior
        assert result["changed"] == 0
        prior = size
        print(
            "Connected",
            size,
            result["newAlerts"],
            json.dumps(dict(metrics, phases=phases)),
            flush=True,
        )
        view, read_stats = measured(engine, lambda: read(c))
        assert view["total"] == size and len(view["roles"]) == min(size, 3) and not view["saved"]
        print("Overview", size, json.dumps(read_stats), flush=True)


def verify(private, host, targets, tokens, tapes):
    from benchmark_ingestion import evidence_root
    from playwright.sync_api import sync_playwright

    folder = evidence_root(private, "v2-r4a") / "screens"
    folder.mkdir(exist_ok=True, parents=True)
    assert folder.resolve().parent.parent == private.resolve()
    with serving(host), sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for index, (width, theme) in enumerate(
                [(1440, "dark"), (1440, "light"), (390, "dark"), (390, "light")], 1
            ):
                journey(browser, tokens[0], tapes[0], folder, index, width, theme)
        finally:
            browser.close()
    with client(host, tokens[0]) as a, client(host, tokens[1]) as b:
        view = read(a)
        keys = view["saved"]
        assert view["total"] == len(keys) == 4
        search = a.post(
            API + "/search",
            json=dict(version=view["version"], profileVersion=None, text=TITLE + " 1"),
        ).json()
        assert search["total"] == 1 and search["items"][0]["id"] in keys
        assert read(a, "/assistant")["turns"][-1]["roleKeys"] == [search["items"][0]["id"]]
        assert not read(b)["saved"] and read(b)["total"] == 0
        assert not read(b, "/assistant")["turns"]
        assert not read(b, "/boards")["notifications"] and not tapes[1].calls
        assert read(b, "/boards")["boards"][0]["status"] == "never_checked"
        assert b.put(API + "/watch", json=dict(version=1, company=COMPANY, enabled=True)).is_success
        measure_boards(b, targets[1][0], tapes[1])
        assert read(b)["total"] == 10000 and not read(b)["saved"]
        assert read(a)["total"] == 4 and len(read(a, "/boards")["notifications"]) == 4
        owner = targets[1][1]
        host.accounts.memberships.remove(owner)
        assert b.get(API + "/boards").status_code == 401
        assert (
            b.post(
                API + "/boards/refresh", json={"operation": str(uuid4()), "source": "lab"}
            ).status_code
            == 401
        )
        assert len(tapes[1].calls) == 14
    engine, user, root = targets[0]
    engine.dispose()
    process = multiprocessing.get_context("spawn").Process(
        target=restarted, args=(engine.url, root, (user.account, user.workspace), keys)
    )
    process.start()
    process.join(90)
    assert process.exitcode == 0
    print("Restart, memberships, bookmarks and notice replay passed.")


def main():
    private = initialize()
    targets = []
    with ExitStack() as stack:
        for i in range(2):
            target = stack.enter_context(database(private, 45461 + i, "board" + str(i)))
            provision(target[0])
            targets.append(target)
        tokens = [secrets.token_urlsafe(36) for _ in targets]
        tapes = [Recording() for _ in targets]
        verify(private, host_for(targets, tokens, tapes), targets, tokens, tapes)
    print("Disposable clusters removed.")


if __name__ == "__main__":
    main()
