"""Offline verification for R9. No broker listener, provider, schedule or real account."""

import argparse
import os
from contextlib import ExitStack
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API, ORIGIN, client, serving
from evaluate_outreach import boot, candidate, check, create, decision, payload
from outreach_smoke import context, isolated, jobs
from studio_smoke import host_for

ROOT = API + "/jobs"


def rehearsal(private, network):
    from app.workbench.samples import listing

    rows = jobs() + [
        listing(name, route="email", accepts_enquiries=True) for name in ("worker", "preflight")
    ]
    with isolated(private, network, 45485, "jobledger") as target, ExitStack() as stack:
        c, app, _, _ = boot(stack, target, rows, network)
        doc = candidate(c, app)[1]["document_id"]
        item = create(c, app, rows[0], doc)
        endpoint = ROOT + "/executor"
        assert c.post(endpoint, json=payload(c, item, "simulate")).status_code == 409
        assert c.post(endpoint, json=payload(c, item, "approve")).status_code == 403
        check(app, 0)
        approved = decision(c, item, "approve")
        first = payload(c, approved, "simulate")
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(lambda _: c.post(endpoint, json=first), range(2))
        assert a.is_success and b.is_success and a.json()["id"] == b.json()["id"]
        assert c.post(endpoint, json=first).json()["status"] == "done"
        check(app, 1)
        before = decision(c, create(c, app, rows[-1]), "approve")
        interrupted = payload(c, before, "simulate")
        with patch("app.workbench.handoff.act", side_effect=TimeoutError("pre-dispatch")):
            stopped = c.post(endpoint, json=interrupted).json()
        assert stopped["status"] == "held"
        assert c.post(endpoint, json=interrupted).json() == stopped
        check(app, 1)
        next_review = decision(c, create(c, app, rows[-2]), "approve")
        req = payload(c, next_review, "simulate")
        app.state.outreach_rehearsal.transport.lose_ack = True
        lost = c.post(endpoint, json=req).json()
        assert lost["status"] == "held" and not lost["resumable"]
        check(app, 2, 2, 1)
        stack.close()
        c, app, _, _ = boot(stack, target, rows, network)
        assert c.post(endpoint, json=req).json() == lost
        assert c.post(endpoint, json=interrupted).json() == stopped
        path = ROOT + "/" + lost["id"]
        assert c.post(path + "/resume").json()["status"] == "held"
        assert c.post(path + "/cancel").status_code == 409
        check(app, 2, 2, 1)
        print("R7 recording only. Two charges. Pre-dispatch and lost acknowledgement held.")


def adapter(network):
    import socket

    import celery
    import redis
    from app.workbench.worker import QUEUES, broker, publish

    def deny(*args):
        network.append("transport")
        raise AssertionError("network")

    with patch.object(socket.socket, "connect", deny):
        seen = []

        def handler(key, revision):
            seen.append((key, revision))
            return "done"

        app, _ = broker(handler, eager=True, domain=handler)
        task = app.tasks["local.work"]
        key = "b" * 64
        assert task.max_retries == 0 and task.ignore_result
        assert app.conf.task_publish_retry is False and not app.conf.result_backend
        assert tuple(q.name for q in app.conf.task_queues) == QUEUES
        assert publish(task, key, {"revision": 2, "queue": "discovery"}) == "queued"
        assert task.apply(args=("invalid", 2)).result == "invalid"
        assert task.apply(args=(key, True)).result == "invalid"
        assert seen == [(key, 2)]
        app.close()
        print(
            "Celery",
            celery.__version__,
            "eager, Redis client",
            redis.__version__,
            "no broker started.",
        )


def document_job(page, c, other):
    from hashlib import sha256

    from app.workbench.samples import seed
    from playwright.sync_api import expect
    from studio_handoff import DRAFT, EXPORT

    seed(c)
    args = dict(preset="backend", pasted="Required: Python, SQL")
    plan = c.post(DRAFT, json=args)
    plan.raise_for_status()
    page_data = plan.json()
    saved = c.post(
        DRAFT,
        json=dict(
            **args, action="save", binding=page_data["binding"], choices=page_data["choices"]
        ),
    )
    saved.raise_for_status()
    page.goto(ORIGIN + "/v2/#/studio")
    page.locator(".tailor").get_by_text("Saved versions", exact=False).click()
    page.get_by_text("Open version 1", exact=False).click()
    box = page.locator(".tailor .copies")
    box.get_by_role("button", name="Queue reviewed export").press("Enter")
    expect(box.get_by_role("button", name="Download PDF")).to_be_visible(timeout=20000)
    [manifest] = c.get(EXPORT).json()["versions"]
    assert manifest["version"] == saved.json()["id"]
    path = EXPORT + "/" + manifest["version"] + "/pdf"
    assert sha256(c.get(path).content).hexdigest() == manifest["files"]["pdf"]["sha256"]
    assert other.get(path).status_code >= 400
    assert len(c.get(ROOT).json()["jobs"]) == 3
    page.goto(ORIGIN + "/v2/#/companies")
    expect(page.get_by_role("region", name="Local jobs")).to_contain_text("Résumé export · done")


def browser(private, network):
    from playwright.sync_api import expect, sync_playwright

    for width in (1440, 390):
        with ExitStack() as stack:
            targets = [
                stack.enter_context(isolated(private, network, 45486 + i, "jobmember" + str(i)))
                for i in range(2)
            ]
            host, tokens, _ = host_for(stack, targets, [], network)
            stack.enter_context(serving(host))
            pw = stack.enter_context(sync_playwright())
            web = pw.chromium.launch()
            stack.callback(web.close)
            ctx = context(web, tokens[0], width, network)
            page = ctx.new_page()
            page.goto(ORIGIN + "/v2/#/companies")
            panel = page.get_by_role("region", name="Local jobs")
            expect(panel).to_be_visible()
            page.get_by_text("Watchlist and source review", exact=False).first.click()
            page.get_by_label("Company name", exact=True).fill("Fictional workplace")
            page.get_by_label("Internship title", exact=True).fill("Fictional engineering intern")
            page.get_by_label("Public listing URL", exact=True).fill(
                "https://example.invalid/opportunity"
            )

            def press(label, page=page):
                button = page.get_by_role("button", name=label, exact=True)
                expect(button).to_be_visible()
                button.press("Enter")

            press("Preview import")
            press("Queue reviewed import")
            expect(panel).to_contain_text("Reviewed import · done", timeout=15000)
            press("Create local digest · 1 unread")
            expect(panel).to_contain_text("Local digest · done", timeout=15000)
            expect(panel).to_contain_text("1 new")
            problems = panel.evaluate(
                "async el=>(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])"
            )
            assert not problems, problems
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            with client(host, tokens[0]) as c, client(host, tokens[1]) as other:
                records = c.get(ROOT).json()["jobs"]
                assert len(records) == 2 and not other.get(ROOT).json()["jobs"]
                path = ROOT + "/" + records[0]["id"]
                assert other.get(path).status_code == 404
                for suffix in ["/resume", "/cancel"]:
                    assert other.post(path + suffix).status_code == 404
                with patch.dict(os.environ, {"CAREERPILOT_LOCAL_JOBS": "disabled"}):
                    assert c.get(path).status_code == 404
                    assert c.get(API + "/tasks").is_success
                    assert len(c.get(API + "/sources").json()["notices"]) == 1
                assert c.get(ROOT).json()["jobs"] == records
                document_job(page, c, other)

            def switch(route, _request=None, *, ctx=ctx, tokens=tokens):
                prior = route.fetch()
                ctx.add_cookies(
                    [
                        dict(
                            name="cp_local",
                            value=tokens[1],
                            url=ORIGIN,
                            httpOnly=True,
                            sameSite="Strict",
                        )
                    ]
                )
                route.fulfill(response=prior)

            page.route(ORIGIN + ROOT, switch, times=1)
            page.reload()
            expect(page.locator("body")).to_contain_text("session expired")
            expect(page.locator("body")).not_to_contain_text("1 new")
            ctx.close()
            print(width, "import, digest, export, keyboard, axe, switch, rollback passed")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--check", choices=["browser", "recovery", "celery"], required=True)
    choice = args.parse_args().check
    private = initialize()
    network = []
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "local"
    if choice == "celery":
        adapter(network)
    elif choice == "recovery":
        rehearsal(private, network)
    else:
        browser(private, network)
    assert not network
    print("External attempts", len(network))


if __name__ == "__main__":
    main()
