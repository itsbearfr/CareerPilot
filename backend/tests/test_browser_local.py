"""Actual headless Chromium, fixed local fixtures only; no employer HTTP or personal data."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.applications.domain import digest
from app.browser.fixtures import ORIGIN, resume_bytes
from app.browser.local import BrowserBlocked, LocalBrowser
from playwright.sync_api import Error

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("style", ["greenhouse", "lever", "ashby"])
@pytest.mark.parametrize("family", ["ai", "sde"])
def test_actual_browser_extraction_fill_and_upload_integrity(style, family):
    with LocalBrowser(style) as browser:
        preview = browser.preview(family)
        result = browser.fill_preview(preview, preview["preview_sha256"])
        assert not result["invalid_fields"] and not result["blockers"]
        assert result["upload_verified"] and result["submission_attempts"] == 0
        assert browser.page.locator("#name").input_value() == "Sandbox Student"
        assert browser.page.locator("#tools").input_value() == "I use Python and SQL."
        assert browser.page.locator("#degree").input_value() == "BTech"
        assert not result["ready_for_live_submission"]
    assert browser.context is None and browser.browser is None


@pytest.mark.parametrize("style", ["greenhouse", "lever", "ashby"])
def test_personal_confirmation_and_unknown_answer_stay_empty(style):
    with LocalBrowser(style, manual=True) as browser:
        p = browser.preview()
        r = browser.fill_preview(p, p["preview_sha256"])
        assert set(r["invalid_fields"]) == {"consent", "why"}
        assert not browser.page.locator("#consent").is_checked()
        assert browser.page.locator("#why").input_value() == ""
        assert r["blockers"]


@pytest.mark.parametrize("gate", ["captcha", "otp", "authentication", "unsupported", "assessment"])
def test_manual_gate_never_fills(gate):
    with LocalBrowser("greenhouse", gate=gate) as browser:
        with pytest.raises(BrowserBlocked):
            browser.preview()
        assert browser.page.locator("#name").input_value() == ""


@pytest.mark.parametrize("style", ["workday", "https://employer.example", "../private", ""])
def test_no_arbitrary_portal_or_session_input(style):
    with pytest.raises(BrowserBlocked):
        LocalBrowser(style)


def test_external_navigation_and_other_local_services_blocked():
    with LocalBrowser("lever") as browser:
        for url in ["https://employer.invalid/apply", "http://127.0.0.1:5678/"]:
            with pytest.raises(Error):
                browser.page.goto(url)
        assert browser.blocked_requests >= 2


@pytest.mark.parametrize("mutation", ["label", "option", "action", "duplicate", "hidden"])
def test_form_change_before_fill_rejected(mutation):
    with LocalBrowser("greenhouse") as browser:
        p = browser.preview()
        changes = {
            "label": "document.querySelector('label').textContent='Changed question'",
            "option": "document.querySelector('option').value='Changed'",
            "action": "document.querySelector('form').action='https://employer.invalid/submit'",
            "duplicate": "document.querySelector('form').append("
            "document.querySelector('#name').cloneNode())",
            "hidden": "document.querySelector('#name').type='hidden'",
        }
        browser.page.evaluate(changes[mutation])
        with pytest.raises(BrowserBlocked):
            browser.fill_preview(p, p["preview_sha256"])
        assert browser.page.locator("#tools").input_value() == ""


def test_exact_preview_expiry_and_attachment_binding():
    with LocalBrowser("ashby") as browser:
        now = datetime.now(UTC)
        p = browser.preview(now=now)
        with pytest.raises(BrowserBlocked, match="preview_binding"):
            browser.fill_preview(p, "0" * 64)
        with pytest.raises(BrowserBlocked, match="expired"):
            browser.fill_preview(p, p["preview_sha256"], now=now + timedelta(days=30))
        changed = deepcopy(p)
        changed["resume_sha256"] = "0" * 64
        changed["preview_sha256"] = digest(
            {k: v for k, v in changed.items() if k != "preview_sha256"}
        )
        with pytest.raises(BrowserBlocked, match="resume_integrity"):
            browser.fill_preview(changed, changed["preview_sha256"])


def test_isolated_context_and_no_submit_surface():
    with LocalBrowser("lever") as first:
        first.context.add_cookies([{"name": "synthetic", "value": "fixture", "url": ORIGIN}])
        assert first.context.cookies()
        assert not hasattr(first, "submit")
    with LocalBrowser("lever") as second:
        assert not second.context.cookies()


def test_synthetic_resume_only():
    assert resume_bytes("ai").startswith(b"%PDF-")
    assert resume_bytes("ai") != resume_bytes("sde")
    with pytest.raises(ValueError):
        resume_bytes("D:/inter_agent/private/personal.pdf")
