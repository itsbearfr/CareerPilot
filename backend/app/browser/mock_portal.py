"""Actual HTML form POST interception to a durable local mock, never a listening server."""

import hashlib
import json
from email import policy
from email.parser import BytesParser
from html import escape

from app.applications.domain import digest
from app.browser.fixtures import ORIGIN, portal_html
from app.browser.local import BrowserBlocked, LocalBrowser, require
from app.browser.mock_store import record_response


class MockPortal(LocalBrowser):
    upload_field = "resume"

    def document(self):
        return portal_html(self.style, self.gate, self.manual)

    def expected_fields(self, preview):
        answers = {a["key"]: a["text"] for a in preview["package"]["answers"]}
        expected = {
            f["name"]: [answers[f["key"]]]
            for f in preview["schema"]["fields"]
            if f["type"] != "file"
        }
        expected[self.upload_field] = [f"synthetic-{preview['package']['resume']['family']}.pdf"]
        expected["resume_sha256"] = [preview["resume_sha256"]]
        return expected

    def __init__(self, sessions, work, binding):
        req = work["request"]
        super().__init__(req["preview"]["portal"], gate=req["gate"], manual=req["manual"])
        self.sessions, self.work, self.binding = sessions, work, binding
        self.post_count = 0
        self.armed = False
        self.response = None

    def _route(self, route):
        try:
            self._local_route(route)
        except Exception:
            # No provider/parser exception text escapes into Playwright's event logger.
            route.abort("failed")

    def _local_route(self, route):
        r = route.request
        if r.method == "GET" and r.url == self.url and r.is_navigation_request():
            # Only this subclass permits a same-origin form POST. Base preview stays no-submit.
            html = self.document().replace(
                "form-action &#39;none&#39;", "form-action &#39;self&#39;"
            )
            route.fulfill(status=200, content_type="text/html", body=html)
        elif (
            self.armed
            and self.post_count == 0
            and r.method == "POST"
            and r.url == ORIGIN + "/disabled-submit"
            and r.is_navigation_request()
        ):
            self.post_count += 1
            self.armed = False
            preview = self.work["request"]["preview"]
            raw = r.post_data_buffer or b""
            require(len(raw) <= 262144, "mock_form_too_large")
            content_type = r.headers.get("content-type", "")
            require(content_type.startswith("multipart/form-data;"), "mock_form_encoding_invalid")
            mime = BytesParser(policy=policy.default).parsebytes(
                ("Content-Type: " + content_type + "\r\n\r\n").encode() + raw
            )
            require(mime.is_multipart(), "mock_form_encoding_invalid")
            fields = {}
            parts = list(mime.iter_parts())
            require(len(parts) <= 50, "mock_form_too_large")
            for part in parts:
                name = part.get_param("name", header="content-disposition")
                require(name and name not in fields, "mock_duplicate_form_field")
                body = part.get_payload(decode=True)
                if part.get_filename() is not None:
                    require(name == self.upload_field, "mock_unexpected_upload")
                    fields[name] = [part.get_filename()]
                    fields["resume_sha256"] = [hashlib.sha256(body).hexdigest()]
                else:
                    fields[name] = [body.decode("utf-8")]
            expected = self.expected_fields(preview)
            self.response = record_response(
                self.sessions, self.binding, fields, expected, "accepted"
            )
            body = (
                '<!doctype html><meta http-equiv="Content-Security-Policy" '
                "content=\"default-src 'none'\">"
            )
            body += '<h1 id="confirmation">' + escape(self.response["confirmation_text"]) + "</h1>"
            body += '<pre id="mock-receipt">' + escape(json.dumps(self.response)) + "</pre>"
            route.fulfill(status=200, content_type="text/html", body=body)
        else:
            self.blocked_requests += 1
            route.abort("blockedbyclient")

    def final_validation(self):
        p = self.work["request"]["preview"]
        require(digest(self.schema()) == p["schema_sha256"], "form_changed_since_preview")
        if self.page.locator("form").evaluate("e=>!e.checkValidity()"):
            raise BrowserBlocked("mock_validation_failure")
        for a in p["package"]["answers"]:
            require(
                not a["blocker"] and self.page.locator("#" + a["key"]).input_value() == a["text"],
                "mock_final_preview_changed",
            )
        asset = self.page.locator("#resume").evaluate(
            "async e=>({name:e.files[0].name,"
            "bytes:[...new Uint8Array(await e.files[0].arrayBuffer())]})"
        )
        require(
            hashlib.sha256(bytes(asset["bytes"])).hexdigest() == p["resume_sha256"]
            and asset["name"] == f"synthetic-{p['package']['resume']['family']}.pdf",
            "mock_final_preview_changed",
        )
        button = self.page.locator('button[type="submit"]')
        require(button.count() == 1 and button.is_enabled(), "mock_submit_control_changed")
        require(
            button.get_attribute("formaction") is None
            and button.get_attribute("formmethod") is None,
            "mock_submit_control_changed",
        )

    def click_once(self):
        require(self.post_count == 0 and not self.armed, "mock_submission_already_attempted")
        self.final_validation()
        self.armed = True
        try:
            self.page.locator('button[type="submit"]').click(timeout=3000)
            self.page.wait_for_url(ORIGIN + "/disabled-submit", timeout=3000)
            evidence = json.loads(self.page.locator("#mock-receipt").inner_text(timeout=3000))
            require(
                self.page.locator("#confirmation").inner_text() == evidence["confirmation_text"],
                "mock_confirmation_mismatch",
            )
            require(evidence == self.response, "mock_confirmation_mismatch")
            return evidence
        finally:
            self.armed = False
