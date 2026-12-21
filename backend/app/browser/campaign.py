"""Dormant real-browser transport for campaign jobs, with a closed local test route.

Normal DOM interaction only. No login profile, CDP, arbitrary JS actions, private API
contract reconstruction, CAPTCHA solving, or automatic uncertain retry.
"""

import os
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.applications.domain import digest
from app.browser.general import GeneralForm, NetworkBoundary
from app.browser.local import ROOT, BrowserBlocked
from app.campaigns import execution
from app.campaigns.authorization import ApplicationScope, require


def run(
    sessions,
    key,
    *,
    asset_loader,
    adapter,
    local_document=None,
    headed=False,
    browser_channel=None,
    resume_pre_effect=False,
):
    from sqlalchemy import text

    # A session-level advisory lock serializes browser contexts across processes without
    # blocking the separate STOP lock. Autocommit avoids an idle transaction during I/O.
    engine = sessions.kw["bind"]
    require(
        engine.url.database
        in {"careerpilot_test", "careerpilot_mvp_test", "careerpilot_applications"}
        and engine.url.host in {"localhost", "127.0.0.1"},
        "campaign_browser_database_required",
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as owner:
        acquired = owner.scalar(
            text("SELECT pg_try_advisory_lock(hashtextextended('campaign-browser-singleton',0))")
        )
        if not acquired:
            return None
        try:
            return _run(
                sessions,
                key,
                asset_loader=asset_loader,
                adapter=adapter,
                local_document=local_document,
                headed=headed,
                browser_channel=browser_channel,
                resume_pre_effect=resume_pre_effect,
            )
        finally:
            owner.execute(
                text("SELECT pg_advisory_unlock(hashtextextended('campaign-browser-singleton',0))")
            )


def _run(
    sessions,
    key,
    *,
    asset_loader,
    adapter,
    local_document=None,
    headed=False,
    browser_channel=None,
    resume_pre_effect=False,
):
    """Internal worker entry, not an exposed dashboard mutation or scheduled consumer.

    asset_loader resolves an already approved hash, never a page-supplied path. Production
    cannot use local_document and local tests cannot open real network destinations.
    """
    token = (
        execution.reclaim(sessions, key) if resume_pre_effect else execution.start(sessions, key)
    )
    if token is None:
        return None
    ledger_guard = execution.Guard(sessions, key, token)
    page = None
    scope = None

    @contextmanager
    def guard():
        with ledger_guard():
            if page is not None and scope is not None and page.url != "about:blank":
                expected, actual = urlsplit(scope.url), urlsplit(page.url)
                root = expected.path.removesuffix("/apply").rstrip("/")
                require(
                    actual.scheme == expected.scheme
                    and actual.netloc == expected.netloc
                    and actual.query == expected.query
                    and (actual.path == root or actual.path.startswith(root + "/")),
                    "application_navigation_identity_changed",
                )
            yield

    started = False
    boundary = None
    try:
        with sessions.begin() as s:
            execution.control(s)
            row = execution.job(s, key)
            _, attempt, _, manifest = execution.check_work(s, row, datetime.now(UTC))
            scope = ApplicationScope.model_validate(row.payload["scope"])
            attempt_id = attempt.id
            real = s.get_bind().url.database == "careerpilot_applications"
            require(
                manifest.adapter_hashes.get(adapter["id"]) == digest(adapter),
                "adapter_not_campaign_authorized",
            )
            require(real == (local_document is None), "transport_environment_mismatch")
        with guard():
            asset = asset_loader(scope.resume_sha256)
        from playwright.sync_api import sync_playwright

        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
        with ExitStack() as stack:
            pw = stack.enter_context(sync_playwright())
            with guard():
                require(
                    browser_channel in {None, "chrome", "msedge"}, "unsupported_browser_channel"
                )
                browser = pw.chromium.launch(
                    headless=not headed, channel=browser_channel, timeout=10000
                )
                stack.callback(browser.close)
                context = browser.new_context(
                    service_workers="block", accept_downloads=False, offline=not real
                )
                context.route_web_socket("**/*", lambda ws: ws.close())
                context.on("page", lambda p: p.close() if len(context.pages) > 1 else None)
                boundary = NetworkBoundary(manifest.destinations, guard=guard)
                if real:
                    context.route("**/*", boundary.route)
                else:
                    # Exact document served from memory; every other destination is aborted.
                    context.route(
                        "**/*",
                        lambda r: (
                            r.fulfill(status=200, content_type="text/html", body=local_document)
                            if r.request.method == "GET" and r.request.url == scope.url
                            else r.abort("blockedbyclient")
                        ),
                    )
                page = context.new_page()
                page.set_default_timeout(3000)
                page.set_default_navigation_timeout(10000)
                page.on("dialog", lambda d: d.dismiss())
                page.goto(scope.url, wait_until="domcontentloaded")
            if real:
                title = page.locator(adapter.get("job_identity_selector", "h1"))
                require(
                    title.count() == 1 and scope.role.casefold() in title.inner_text().casefold(),
                    "employer_job_identity_unverified",
                )
            form = GeneralForm(
                page,
                scope.answers,
                guard=guard,
                adapter=adapter.get("labels", {}),
                consent_labels=scope.declarations,
                submit_label=adapter.get("submit_label"),
            )
            # Authorized form filling may cause employer autosave/upload POSTs. Network
            # mutation remains behind the ledger guard and the exact destination rules.
            execution.before_fill(sessions, key, token)
            boundary.effects_enabled = True
            preview = form.fill(asset=asset, expected_asset_hash=scope.resume_sha256)

            def commit_intent():
                nonlocal started
                execution.intent(sessions, key, token, preview)
                started = True

            proof = form.submit_once(
                commit_intent=commit_intent,
                confirmation_selector=adapter["confirmation_selector"],
                receipt_selector=adapter["receipt_selector"],
            )
            require(
                any(
                    d.permits(proof["url"], "GET", datetime.now(UTC)) for d in manifest.destinations
                ),
                "confirmation_destination_unapproved",
            )
            evidence = {k: v for k, v in proof.items() if k != "sha256"}
            evidence.update(
                simulated=not real,
                attempt_id=attempt_id,
                package_sha256=scope.package_sha256,
                authority_sha256=manifest.fingerprint(),
            )
            evidence["sha256"] = digest(evidence)
        return execution.finish(sessions, key, token, "confirmed", evidence)
    except Exception as exc:
        # No provider error text/PII in logs. Once a click may have begun, never retry.
        kind = (
            "uncertain"
            if started or (boundary and boundary.effect_requests)
            else "manual_required"
            if isinstance(exc, BrowserBlocked)
            else "not_attempted"
        )
        return execution.finish(sessions, key, token, kind)


def inspect_headed(
    *,
    url,
    policies,
    destinations,
    approved_facts,
    evidence_dir,
    prior_counts,
    read_only_data_urls=(),
):
    """Live read-only acceptance entry using this worker's form engine and network guard.

    No claim, STOP change, asset loader, filling, upload or submission is reachable here.
    Facts are used for in-memory mapping only, never injected into the page.
    Inspection is not an application attempt or permission to execute a package.
    """
    from app.browser.readonly import inspect_live

    return inspect_live(
        url=url,
        policies=policies,
        destinations=destinations,
        approved_facts=approved_facts,
        evidence_dir=evidence_dir,
        prior_counts=prior_counts,
        read_only_data_urls=read_only_data_urls,
    )
