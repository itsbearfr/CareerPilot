"""Render and download a redacted job projection in two synthetic workspaces."""

import json
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, serving
from outreach_smoke import context
from student_identity import flags, grant, host_for, login, offline, space


def main():
    private = initialize()
    flags()
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "inline"
    net = []
    offline(net)
    from app.dashboard.student import FixtureIssuer
    from playwright.sync_api import expect, sync_playwright

    folder = Path(mkdtemp(prefix="review-trace-", dir=private))
    print("Synthetic images", folder.name, flush=True)
    with ExitStack() as stack:
        targets = [stack.enter_context(space(private, i)) for i in range(2)]
        host, _ = host_for(targets, [], FixtureIssuer())
        users = []
        for i, target in enumerate(targets):
            name = "Student" + str(i)
            grant(target, name)
            users.append(login(stack, host, name, target[1]))
        first = users[0]
        job = dict(
            company="Private Sample",
            title="Backend intern",
            application_url="https://sample.invalid/secret",
        )
        body = dict(
            version=first.get(API).json()["version"],
            batch=dict(source="manual", board="demo", jobs=[job]),
        )
        body["confirm"] = first.post(API + "/sources", json=body).json()["fingerprint"]
        saved = first.post(API + "/jobs/discovery", json=body)
        assert saved.status_code == 200, saved.status_code
        assert saved.json()["status"] == "done"
        stack.enter_context(serving(host))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        for i, width in enumerate([1440, 390]):
            ctx = context(browser, users[i].cookies.get("cp_local"), width, net)
            page = ctx.new_page()
            page.goto(ORIGIN + "/v2/#/settings")
            area = page.locator(".workspace-trace")
            button = area.get_by_role("button", name="Download private diagnostics")
            expect(button).to_be_visible()
            area.locator("summary").press("Enter")
            expect(area).to_contain_text("No recent job" if i else "discovery · done")
            violations = area.evaluate("async el=>(await axe.run(el)).violations.map(v=>v.id)")
            assert not violations, violations
            for zoom in [1, 1.25, 1.5, 2] if not i else [1]:
                page.evaluate("z=>document.documentElement.style.zoom=z", zoom)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.evaluate("document.documentElement.style.zoom=1")
            area.screenshot(path=folder / f"health-{width}.png")
            with page.expect_download(timeout=8000) as event:
                button.press("Enter")
            download = event.value
            assert download.suggested_filename == "careerpilot-diagnostics.json"
            raw = download.path().read_text("utf8")
            assert not any(
                s in raw
                for s in ("Private Sample", "sample.invalid", saved.json()["id"], "Backend intern")
            )
            trace = json.loads(raw)
            if not i:
                assert trace["recent"][0]["correlation"] == saved.json()["correlation"]
            else:
                assert not trace["recent"]
            download.delete()
            area.get_by_role("button", name="Check again").click()
            expect(area).to_contain_text("Workspace checked.")
            ctx.close()
            print(width, "redacted download, scoped axe, refresh, isolation passed", flush=True)
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
