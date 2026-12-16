"""Closed local preview harness. No submit method, real URLs, sessions or asset paths."""

import hashlib
import os
import re
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from pathlib import Path

from app.applications.domain import digest
from app.applications.fixtures import scenario
from app.applications.preparation import Question, SandboxDocumentImporter, prepare
from app.browser.compatibility import analyze_schema
from app.browser.fixtures import GATES, ORIGIN, PORTALS, portal_html, resume_bytes

ROOT = Path(__file__).resolve().parents[3]
EXTRACT = """form => ({action: form.action, method: form.method, enctype: form.enctype,
 fields: [...form.querySelectorAll('input,textarea,select')].map(e => ({
 key:e.id, name:e.name, tag:e.tagName.toLowerCase(), type:e.type,
 label:(e.getAttribute('aria-label') || [...(e.labels||[])].map(l=>{
   const c=l.cloneNode(true);
   c.querySelectorAll('input,textarea,select,button').forEach(x=>x.remove());
   return c.textContent;
 }).join(' ')).trim(),
 required:e.required, aria_required:e.getAttribute('aria-required'), role:e.getAttribute('role'),
 hidden:e.hidden || e.type==='hidden', disabled:e.disabled, multiple:e.multiple,
 accept:e.getAttribute('accept'),
 size_hint:(e.closest('[data-file-control]')||e.parentElement)?.textContent?.slice(0,400)||'',
 options:e.tagName==='SELECT'?[...e.options].map(o=>({value:o.value,text:o.text})):[]
 }))})"""


class BrowserBlocked(ValueError):
    """Safe blocker code only; no page text or personal values in exceptions."""


def require(value, code):
    if not value:
        raise BrowserBlocked(code)


def questions_for(schema):
    fields = schema["fields"]
    keys = [f["key"] for f in fields]
    require(len(fields) <= 50 and len(set(keys)) == len(keys), "ambiguous_form_fields")
    result = []
    for f in fields:
        require(bool(re.fullmatch(r"[a-z][a-z0-9_]{0,63}", f["key"])), "unsupported_field_key")
        require(f["label"] and not f["disabled"] and not f["multiple"], "unsupported_field")
        require(
            f["type"] in {"text", "textarea", "select-one", "file", "checkbox"},
            "unsupported_field_type",
        )
        if f["type"] == "file":
            require(f["key"] == "resume" and f["accept"] == ".pdf", "unsupported_upload")
            continue
        mapping = {"Full name": "full_name", "Degree": "degree"}
        result.append(
            Question(
                key=f["key"],
                text=f["label"],
                candidate_field=mapping.get(f["label"]),
                requires_confirmation=f["type"] == "checkbox",
            )
        )
    return result


class LocalBrowser(AbstractContextManager):
    """A new headless process/context per run. All requests fulfilled locally or aborted."""

    def __init__(self, style, *, gate="none", manual=False):
        require(style in PORTALS and gate in GATES, "unsupported_local_fixture")
        self.style, self.gate, self.manual = style, gate, manual
        self.url = ORIGIN + "/" + style
        self.blocked_requests = 0
        self.pw = self.browser = self.context = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        # No user browser profile, CDP endpoint, external executable or storage-state input.
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
        try:
            self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch(headless=True, timeout=10000)
            self.context = self.browser.new_context(
                service_workers="block", accept_downloads=False, offline=True
            )
            self.context.route("**/*", self._route)
            self.context.route_web_socket("**/*", lambda ws: ws.close())
            self.page = self.context.new_page()
            self.page.set_default_timeout(3000)
            self.page.on("dialog", lambda dialog: dialog.dismiss())
            self.page.goto(self.url, wait_until="domcontentloaded")
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise BrowserBlocked("local_browser_start_failed") from None

    def _route(self, route):
        r = route.request
        if r.method == "GET" and r.url == self.url and r.is_navigation_request():
            route.fulfill(
                status=200,
                content_type="text/html",
                body=portal_html(self.style, self.gate, self.manual),
            )
        else:
            self.blocked_requests += 1
            route.abort("blockedbyclient")

    def __exit__(self, *_):
        for obj, method in [(self.context, "close"), (self.browser, "close"), (self.pw, "stop")]:
            if obj:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
        self.context = self.browser = self.pw = None

    def schema(self):
        require(self.page.url == self.url, "navigation_changed")
        for selector, reason in [
            (".g-recaptcha,[data-sitekey]", "captcha_manual_required"),
            ('[autocomplete="one-time-code"]', "otp_manual_required"),
            ('input[type="password"]', "authentication_manual_required"),
            ("iframe", "unsupported_embedded_portal"),
            ("[data-assessment]", "assessment_candidate_required"),
        ]:
            require(self.page.locator(selector).count() == 0, reason)
        require(self.page.locator("form").count() == 1, "unsupported_form_count")
        value = self.page.locator("form").evaluate(EXTRACT)
        require(
            value["action"] == ORIGIN + "/disabled-submit"
            and value["method"] == "post"
            and value["enctype"] == "multipart/form-data",
            "form_target_changed",
        )
        questions_for(value)
        return value

    def compatibility(self):
        """Local-only review; deliberately does not relax schema/fill/submit acceptance."""
        require(self.page.url == self.url, "navigation_changed")
        require(self.page.locator("form").count() == 1, "unsupported_form_count")
        return analyze_schema(self.page.locator("form").evaluate(EXTRACT))

    def preview(self, family="ai", now=None):
        now = now or datetime.now(UTC)
        schema = self.schema()
        _, prep = scenario(now)
        # Source-validated synthetic facts/answer bank; no candidate archive or file loading.
        bundle = SandboxDocumentImporter().load(prep.bundle, prep.snapshots, now)
        resumes = [
            r.model_copy(update={"sha256": hashlib.sha256(resume_bytes(r.family)).hexdigest()})
            for r in prep.resumes
        ]
        package = prepare(
            bundle,
            prep.snapshots,
            prep.job,
            family,
            resumes,
            questions_for(schema),
            now,
            duplicate_checked=True,
        )
        require(package.resume is not None, "verified_resume_required")
        return self.package_preview(package, schema)

    def package_preview(self, package, schema=None):
        """Preview the persisted package; never regenerate worker answers from fixture defaults."""
        schema = self.schema() if schema is None else schema
        require(package.resume is not None, "verified_resume_required")
        value = {
            "mode": "local_mock_preview",
            "portal": self.style,
            "schema": schema,
            "schema_sha256": digest(schema),
            "package": package.model_dump(mode="json"),
            "resume_sha256": package.resume.sha256,
            "submission_authorized": False,
        }
        value["preview_sha256"] = digest(value)
        return value

    def fill_preview(self, preview, expected_hash, now=None, *, effect_guard=nullcontext):
        now = now or datetime.now(UTC)
        from app.applications.preparation import Package

        require(
            preview["preview_sha256"]
            == expected_hash
            == digest({k: v for k, v in preview.items() if k != "preview_sha256"}),
            "preview_binding_changed",
        )
        require(
            preview["mode"] == "local_mock_preview"
            and preview["portal"] == self.style
            and preview["submission_authorized"] is False,
            "local_preview_only",
        )
        require(digest(self.schema()) == preview["schema_sha256"], "form_changed_since_preview")
        package = Package.model_validate(preview["package"])
        require(
            package.content_hash() == package.package_hash and package.expires_at > now,
            "package_invalid_or_expired",
        )
        asset = resume_bytes(package.resume.family)
        require(
            hashlib.sha256(asset).hexdigest() == package.resume.sha256 == preview["resume_sha256"],
            "resume_integrity_changed",
        )
        for answer in package.answers:
            if answer.blocker or answer.text is None:
                continue
            element = self.page.locator("#" + answer.key)
            f = next(f for f in preview["schema"]["fields"] if f["key"] == answer.key)
            if f["type"] == "select-one":
                require(answer.text in [o["value"] for o in f["options"]], "answer_not_in_options")
                with effect_guard():
                    element.select_option(answer.text)
            else:
                require(f["type"] in {"text", "textarea"}, "manual_field_not_fillable")
                with effect_guard():
                    element.fill(answer.text)
        with effect_guard():
            self.page.locator("#resume").set_input_files(
                {
                    "name": f"synthetic-{package.resume.family}.pdf",
                    "mimeType": "application/pdf",
                    "buffer": asset,
                }
            )
        require(digest(self.schema()) == preview["schema_sha256"], "form_changed_during_fill")
        invalid = self.page.locator(":invalid").evaluate_all("es=>es.filter(e=>e.id).map(e=>e.id)")
        uploaded = self.page.locator("#resume").evaluate(
            "async e=>({name:e.files[0].name, "
            "bytes:[...new Uint8Array(await e.files[0].arrayBuffer())]})"
        )
        require(
            hashlib.sha256(bytes(uploaded["bytes"])).hexdigest() == package.resume.sha256,
            "browser_upload_hash_mismatch",
        )
        return {
            "mode": "local_mock_preview",
            "preview_sha256": expected_hash,
            "invalid_fields": invalid,
            "blockers": package.blockers,
            "upload_verified": True,
            "submission_attempts": 0,
            "ready_for_live_submission": False,
            "blocked_requests": self.blocked_requests,
        }
