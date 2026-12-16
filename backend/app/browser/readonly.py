"""Headed live inspection for the campaign worker; no form-effect API is exposed."""

import json
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.applications.domain import digest
from app.browser.general import GENERAL_EXTRACT, GeneralForm, NetworkBoundary
from app.browser.inspection import public_addresses, robots_policy
from app.browser.local import ROOT, BrowserBlocked, require


def safe_url(url):
    p = urlsplit(url)
    return p.scheme + "://" + p.netloc + p.path  # Never persist queries, tokens or fragments.


class ReadBoundary(NetworkBoundary):
    """GET-only public document/script/style reads. Unknown dependencies stay blocked."""

    def __init__(
        self, destinations, *, guard, policies, document, prior_counts, read_only_data_urls=()
    ):
        super().__init__(destinations, guard=guard, max_requests=50)
        self.policies, self.document = policies, document
        self.host_counts = dict(prior_counts)
        self.events = []
        self.read_only_data_urls = frozenset(read_only_data_urls)

    def permitted(self, url, method, resource_type):
        p = urlsplit(url)
        if method != "GET" or p.query or p.fragment or p.hostname not in self.policies:
            return False
        if resource_type == "document":
            if url != self.document:
                return False
        elif resource_type in {"xhr", "fetch"} and url in self.read_only_data_urls:
            pass  # Exact reviewed public dependency, never arbitrary API paths.
        elif resource_type not in {"script", "stylesheet"}:
            return False
        return (
            any(d.permits(url, method, datetime.now(UTC)) for d in self.destinations)
            and robots_policy(self.policies[p.hostname], url)[0]
        )

    def route(self, route):
        req = route.request
        event = {
            "at": datetime.now(UTC).isoformat(),
            "method": req.method,
            "url": safe_url(req.url),
            "type": req.resource_type,
            "result": "blocked",
        }
        self.events.append(event)
        if not self.permitted(req.url, req.method, req.resource_type):
            self.blocked += 1
            route.abort("blockedbyclient")
            return
        host = urlsplit(req.url).hostname
        delay = robots_policy(self.policies[host], req.url)[1]
        wait = max(0, delay - (self.monotonic() - self.last_request.get(host, -100)))
        if wait:
            self.sleep(wait)
        before = self.requests
        super().route(route)
        if self.requests > before:
            event["result"] = "requested"


def inspect_live(
    *,
    url,
    policies,
    destinations,
    approved_facts,
    evidence_dir,
    prior_counts,
    read_only_data_urls=(),
):
    from playwright.sync_api import sync_playwright

    out = Path(evidence_dir).resolve()
    require(out.is_relative_to((ROOT / "private").resolve()), "private_evidence_required")
    out.mkdir(parents=True, exist_ok=True)
    require(not (out / "inspection.json").exists(), "inspection_already_recorded")
    require(urlsplit(url).scheme == "https", "public_https_required")
    for host in policies:
        public_addresses(host)
    began = time.monotonic()

    @contextmanager
    def guard():
        require(time.monotonic() - began < 180, "inspection_deadline")
        yield

    boundary = ReadBoundary(
        destinations,
        guard=guard,
        policies=policies,
        document=url,
        prior_counts=prior_counts,
        read_only_data_urls=read_only_data_urls,
    )
    require(boundary.permitted(url, "GET", "document"), "inspection_document_not_allowed")
    # Preflight the actual network gate; no synthetic portal or fake submission is used.
    require(not boundary.permitted(url, "POST", "document"), "readonly_guard_failed")
    require(not boundary.permitted(url + "?name=blocked", "GET", "document"), "query_guard_failed")
    require(not boundary.permitted(url, "GET", "fetch"), "fetch_guard_failed")
    require(
        not boundary.permitted("https://example.invalid/", "GET", "document"), "origin_guard_failed"
    )
    report = {
        "at": datetime.now(UTC).isoformat(),
        "url": url,
        "headed": True,
        "executor": "app.browser.campaign.inspect_headed",
        "live_network": True,
        "guard_checks": 4,
        "forms": [],
        "mapping": [],
        "navigation": "not_started",
        "fill": "not_attempted_readonly",
        "upload": "not_attempted_readonly",
        "validation": "not_attempted_readonly",
        "submission": "not_attempted_readonly",
    }
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=False,
                channel="chrome",
                timeout=10000,
                args=["--disable-background-networking"],
            )
            try:
                ctx = browser.new_context(
                    service_workers="block",
                    accept_downloads=False,
                    viewport={"width": 1280, "height": 900},
                    user_agent="CareerPilot/1.0 (read-only applicant inspection)",
                )
                ctx.route_web_socket("**/*", lambda ws: ws.close())
                ctx.route("**/*", boundary.route)
                ctx.on("page", lambda p: p.close() if len(ctx.pages) > 1 else None)
                page = ctx.new_page()
                page.set_default_timeout(3000)
                page.on("dialog", lambda dialog: dialog.dismiss())
                page.on(
                    "response",
                    lambda response: boundary.events.append(
                        {
                            "url": safe_url(response.url),
                            "status": response.status,
                            "event": "response",
                        }
                    ),
                )
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=150000)
                    report["navigation"] = (
                        "loaded" if response and response.status == 200 else "held"
                    )
                    report["status"] = response.status if response else None
                    page.wait_for_timeout(1500)
                except Exception as exc:
                    report["navigation"] = type(exc).__name__
                report["final_url"] = safe_url(page.url)
                report["title"] = page.title()[:200]
                forms = page.locator("form")
                for index in range(min(forms.count(), 10)):
                    form = forms.nth(index)
                    schema = form.evaluate(GENERAL_EXTRACT)
                    schema["visible"] = form.is_visible()
                    schema["accessibility_sha256"] = digest(form.aria_snapshot())
                    report["forms"].append(schema)
                engine = GeneralForm(page, approved_facts, guard=guard)
                try:
                    _, schema = engine.inspect()
                    report["form_gate"] = "passed"
                    for field in schema["fields"]:
                        item = {
                            k: field.get(k) for k in ("key", "name", "type", "label", "required")
                        }
                        try:
                            actions = engine.plan({"fields": [field]})
                            item["result"] = [a[1] for a in actions] or ["untouched"]
                        except BrowserBlocked as exc:
                            item["blocked"] = str(exc)
                        report["mapping"].append(item)
                except BrowserBlocked as exc:
                    report["form_gate"] = str(exc)
                # Redact every editable value even in the anonymous empty page.
                page.screenshot(
                    path=str(out / "redacted.png"),
                    full_page=True,
                    mask=[page.locator("input,textarea,[contenteditable=true]")],
                )
                report["screenshot"] = "redacted.png"
                page.wait_for_timeout(2500)  # Leave the headed result visible briefly.
            finally:
                browser.close()
    except Exception as exc:
        report["error_class"] = type(exc).__name__
        if isinstance(exc, BrowserBlocked):
            report["error_code"] = str(exc)
    finally:
        report.update(
            requests=boundary.requests,
            blocked=boundary.blocked,
            effect_requests=boundary.effect_requests,
            host_counts=boundary.host_counts,
            elapsed=round(time.monotonic() - began, 3),
        )
        (out / "execution_trace.json").write_text(
            json.dumps(boundary.events, indent=2), encoding="utf-8"
        )
        (out / "inspection.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
