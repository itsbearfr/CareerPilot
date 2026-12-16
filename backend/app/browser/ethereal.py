"""Restricted Ethereal production transport, prepared but not activated.

Anonymous cache-brokered Chromium at the real origin. No direct network, credentials,
real assets or application mutations are authorized by construction in this build.
"""

import hashlib
import json
import os
import threading
import time
from contextlib import AbstractContextManager
from datetime import UTC, datetime

from app.applications.domain import digest
from app.browser.inspection import ROOT
from app.browser.local import EXTRACT, require
from app.browser.passive import CSP, DenyProxy

ORIGIN = "https://etherealsoftech.com"
DOCUMENT = ORIGIN + "/careers/apply/?role=internship-program&track=ai-ml"
MANIFEST = ROOT / "config/ethereal_runtime_proposal.json"
IDS = {
    "name": "af-name",
    "email": "af-email",
    "phone": "af-phone",
    "role": "af-role",
    "cv": "af-cv-file",
    "portfolio": "af-portfolio",
    "message": "af-message",
    "consent": "af-consent",
}
TYPES = {
    "name": "text",
    "email": "email",
    "phone": "tel",
    "role": "select-one",
    "cv": "file",
    "portfolio": "url",
    "message": "textarea",
    "consent": "checkbox",
    "website": "text",
}


def verify_asset(asset, expected_hash):
    require(isinstance(asset, bytes) and asset.startswith(b"%PDF-"), "pdf_required")
    require(
        len(asset) <= 2_000_000 and hashlib.sha256(asset).hexdigest() == expected_hash,
        "attachment_integrity_failed",
    )


def mapping(schema):
    """Use observed IDs AND field names/types; refuse added/ambiguous controls."""
    fields = schema["fields"]
    require(len(fields) == 9 and {f["name"] for f in fields} == set(TYPES), "employer_form_changed")
    for f in fields:
        name = f["name"]
        require(
            f["type"] == TYPES[name] and not f["disabled"] and not f["multiple"],
            "employer_control_changed",
        )
        if name != "website":
            require(f["key"] == IDS[name], "employer_selector_changed")
        else:
            require(f["hidden"], "honeypot_not_hidden")
    return {f["name"]: f["key"] for f in fields if f["name"] != "website"}


class EtherealBrowser(AbstractContextManager):
    """Render verified broker responses only; never pass browser requests to the network.

    cache maps exact URLs to (bytes, MIME), receipts bind every resource hash. Future
    public acquisition requires separate bounded approval. No routine Bear dependency.
    """

    def __init__(self, cache, receipts, *, headless=True, render_seconds=2):
        self.manifest = json.loads(MANIFEST.read_text("utf-8"))
        allowed = {r["url"]: r["kind"] for r in self.manifest["urls"]}
        require(DOCUMENT in cache and set(cache) <= set(allowed), "unapproved_runtime_resource")
        require(set(cache) == set(receipts), "resource_evidence_missing")
        require(sum(len(v[0]) for v in cache.values()) <= 16_777_216, "batch_size_exceeded")
        require(0 <= render_seconds <= 20, "render_deadline")
        for url, (body, mime) in cache.items():
            require(len(body) <= 2_097_152, "resource_size_exceeded")
            kinds = {
                "document": {"text/html"},
                "script": {"application/javascript", "text/javascript"},
                "policy": {"text/plain"},
            }
            require(mime in kinds[allowed[url]], "resource_mime_mismatch")
            require(receipts[url] == hashlib.sha256(body).hexdigest(), "resource_hash_mismatch")
        self.cache, self.receipts = cache, receipts
        self.headless, self.render_seconds = headless, render_seconds
        self.pw = self.browser = self.context = self.proxy = None
        self.served, self.blocked, self.errors = [], [], []
        self.started = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
        self.started = time.monotonic()
        try:
            self.proxy = DenyProxy()
            threading.Thread(target=self.proxy.serve_forever, daemon=True).start()
            self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch(
                headless=self.headless,
                timeout=10000,
                proxy={
                    "server": f"http://127.0.0.1:{self.proxy.server_address[1]}",
                    "bypass": "<-loopback>",
                },
                args=[
                    "--disable-background-networking",
                    "--disable-quic",
                    "--host-resolver-rules=MAP * ~NOTFOUND",
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                ],
            )
            self.context = self.browser.new_context(
                offline=True, service_workers="block", accept_downloads=False
            )
            self.context.route_web_socket("**/*", lambda ws: ws.close())
            self.context.add_init_script("""window.open=()=>null;
              for(const n of ['RTCPeerConnection','webkitRTCPeerConnection'])
                Object.defineProperty(window,n,{value:undefined,configurable:false});""")
            self.page = self.context.new_page()
            self.context.on("page", lambda p: p.close() if p != self.page else None)
            self.page.on("dialog", lambda d: d.dismiss())
            self.page.on("download", lambda d: d.cancel())
            self.page.on(
                "pageerror",
                lambda e: self.errors.append("script_error") if len(self.errors) < 50 else None,
            )
            self.context.route("**/*", self._route)
            self.page.set_default_timeout(3000)
            self.page.goto(DOCUMENT, wait_until="domcontentloaded", timeout=15000)
            self.page.wait_for_timeout(self.render_seconds * 1000)
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def _route(self, r):
        q = r.request
        try:
            main = q.frame == self.page.main_frame
        except Exception:
            main = False
        allowed = (
            q.method == "GET"
            and q.url in self.cache
            and main
            and time.monotonic() - self.started < 45
            and len(self.served) < 100
            and (
                (
                    q.url == DOCUMENT
                    and q.resource_type == "document"
                    and DOCUMENT not in self.served
                )
                or (q.url != DOCUMENT and q.resource_type == "script")
            )
        )
        if allowed:
            body, mime = self.cache[q.url]
            self.served.append(q.url)
            r.fulfill(
                status=200,
                body=body,
                content_type=mime,
                headers={
                    "Content-Security-Policy": CSP,
                    "Referrer-Policy": "no-referrer",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        else:
            if len(self.blocked) < 200:
                # Do not retain arbitrary URLs/query values a hostile script might generate.
                self.blocked.append({"method": q.method, "kind": q.resource_type})
            r.abort("blockedbyclient")

    def inspect(self):
        require(self.page.url == DOCUMENT, "unexpected_navigation")
        for selector, code in [
            (".g-recaptcha,[data-sitekey]", "captcha_manual_required"),
            ('[autocomplete="one-time-code"]', "otp_manual_required"),
            ("input[type=password]", "authentication_manual_required"),
            ("iframe", "embedded_portal_manual_required"),
            ("[data-assessment]", "assessment_manual_required"),
        ]:
            require(self.page.locator(selector).count() == 0, code)
        require(self.page.locator("form").count() == 1, "ambiguous_employer_form")
        schema = self.page.locator("form").evaluate(EXTRACT)
        # Never collect values, cookies, hidden tokens, screenshots or complete page text here.
        mapping(schema)
        controls = self.page.locator("form button[type=submit]").count()
        result = {
            "url": DOCUMENT,
            "schema": schema,
            "schema_sha256": digest(schema),
            "submit_controls": controls,
            "resources": self.receipts,
            "blocked_requests": self.blocked,
            "script_errors": self.errors,
            "submission_contract_verified": False,
            "external_actions_enabled": False,
            "captured_at": datetime.now(UTC).isoformat(),
        }
        result["sha256"] = digest(result)
        return result

    def plan(
        self, answers, consent_text, asset_hash, *, attachment_filename="AI-Engineering-Resume.pdf"
    ):
        """Pure preview of the observed controls; no filling, asset read or upload."""
        evidence = self.inspect()
        require(
            attachment_filename.endswith(".pdf")
            and not any(c in attachment_filename for c in "/\\\r\n")
            and len(attachment_filename) <= 160,
            "invalid_attachment_name",
        )
        require(
            set(answers) == {"name", "email", "phone", "role", "portfolio", "message"},
            "answer_keys_changed",
        )
        require(
            all(answers[k] for k in ("name", "email", "phone", "role", "message")),
            "required_answer_missing",
        )
        fields = {f["name"]: f for f in evidence["schema"]["fields"]}
        require(fields["consent"]["label"] == consent_text, "consent_changed")
        require(
            answers["role"] in {v["value"] for v in fields["role"]["options"]}, "role_unavailable"
        )
        payload = {
            "url": DOCUMENT,
            "owner": "careerpilot",
            "fields": answers,
            "consent": consent_text,
            "attachment_sha256": asset_hash,
            "attachment_filename": attachment_filename,
            "schema_sha256": evidence["schema_sha256"],
            "resource_hashes": self.receipts,
            "actions": ["fill", "upload", "consent", "submit"],
            "execution_authorized": False,
            "employer_contract_verified": False,
        }
        return {**payload, "package_hash": digest(payload)}

    def _effect_guard(self, operation):
        # This is deliberately not an environment toggle or caller-supplied boolean.
        # A reviewed production ledger/permit bridge replaces this latch only after GO.
        require(False, "production_effect_authority_unavailable")

    def _validate_plan(self, plan):
        require(
            plan["package_hash"] == digest({k: v for k, v in plan.items() if k != "package_hash"}),
            "exact_package_changed",
        )
        require(
            plan["url"] == DOCUMENT and plan["owner"] == "careerpilot", "wrong_application_owner"
        )
        require(self.inspect()["schema_sha256"] == plan["schema_sha256"], "employer_form_changed")

    def fill(self, plan):
        self._effect_guard("fill")
        self._validate_plan(plan)
        for name, value in plan["fields"].items():
            self._effect_guard("fill")
            field = self.page.locator("#" + IDS[name])
            if name == "role":
                field.select_option(value)
            else:
                field.fill(value)
        require(not self.page.locator("[name=website]").input_value(), "honeypot_changed")

    def upload(self, plan, asset, filename):
        self._effect_guard("upload")
        self._validate_plan(plan)
        verify_asset(asset, plan["attachment_sha256"])
        require(filename == plan["attachment_filename"], "unapproved_attachment_name")
        self._effect_guard("upload")
        self.page.locator("#af-cv-file").set_input_files(
            {"name": filename, "mimeType": "application/pdf", "buffer": asset}
        )

    def final_preview(self, plan, *, accept_consent=False):
        self._effect_guard("consent")
        self._validate_plan(plan)
        require(accept_consent is True, "explicit_consent_required")
        self.page.locator("#af-consent").check()
        for name, value in plan["fields"].items():
            require(
                self.page.locator("#" + IDS[name]).input_value() == value, "filled_value_changed"
            )
        asset = self.page.locator("#af-cv-file").evaluate(
            "async e=>e.files.length===1?[...new Uint8Array(await e.files[0].arrayBuffer())]:[]"
        )
        verify_asset(bytes(asset), plan["attachment_sha256"])
        require(
            self.page.locator("form").evaluate("e=>e.checkValidity()"), "client_validation_failed"
        )
        value = {
            "package_hash": plan["package_hash"],
            "attachment_sha256": plan["attachment_sha256"],
            "consent_accepted": True,
            "captured_at": datetime.now(UTC).isoformat(),
        }
        return {**value, "sha256": digest(value)}

    def submit(self, plan, *, dispatch_intent, collect_confirmation):
        self._effect_guard("submit")
        self._validate_plan(plan)
        # This must be established from the separately approved employer-runtime inspection.
        require(plan["employer_contract_verified"] is True, "employer_contract_unverified")
        require(
            self.page.locator("form button[type=submit]").count() == 1, "ambiguous_submit_control"
        )
        dispatch_intent(plan)  # Durable intent BEFORE the action; errors after this are uncertain.
        self._effect_guard("submit")
        self.page.locator("form button[type=submit]").click(no_wait_after=True)
        # Receipt-specific verifier must bind employer response, attempt and package; text
        # alone or a 200 status cannot establish submission. Never retry here.
        return collect_confirmation(plan)

    def __exit__(self, *_):
        for obj, method in [
            (self.context, "close"),
            (self.browser, "close"),
            (self.pw, "stop"),
            (self.proxy, "shutdown"),
            (self.proxy, "server_close"),
        ]:
            if obj:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
        self.context = self.browser = self.pw = self.proxy = None
