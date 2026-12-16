"""Evidence-grounded normal browser interaction; no private API guessing or credential reuse.

The caller supplies a disposable page with network isolation and a durable effect guard.
This engine never grants authority, generates personal facts, or retries a submit click.
"""

import hashlib
import re
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.applications.domain import digest
from app.browser.compatibility import MANUAL_WORDS
from app.browser.local import EXTRACT, BrowserBlocked, require

ALIASES = {
    "name": {"name", "full name", "your name", "legal name"},
    "first_name": {"first name", "given name"},
    "last_name": {"last name", "family name", "surname"},
    "email": {"email", "email address", "your email"},
    "phone": {"phone", "phone number", "telephone", "mobile number"},
    "degree": {"degree", "qualification"},
    "location": {"location", "current location", "city"},
    "portfolio": {"portfolio", "portfolio url", "website url"},
    "linkedin": {"linkedin", "linkedin url", "linkedin profile"},
    "availability": {"availability", "available from", "start date"},
    "graduation_year": {"graduation year", "expected graduation year"},
    "message": {"cover letter", "why are you interested in this role?"},
}

# Native controls reuse the shared extractor. ARIA-only buttons are included explicitly;
# they are never treated as native <select> elements or matched by screen coordinates.
GENERAL_EXTRACT = (
    """form => {
 const result = ("""
    + EXTRACT
    + """)(form);
 for (const e of form.querySelectorAll('[role="combobox"]')) {
   if (['INPUT','SELECT','TEXTAREA'].includes(e.tagName)) continue;
   const ids=(e.getAttribute('aria-labelledby')||'').split(/\\s+/).filter(Boolean);
   result.fields.push({key:e.id,name:e.getAttribute('name'),tag:e.tagName.toLowerCase(),
     type:'combobox',role:'combobox',label:(e.getAttribute('aria-label')||
       ids.map(id=>document.getElementById(id)?.textContent||'').join(' ')).trim(),
     required:e.getAttribute('aria-required')==='true',
     aria_required:e.getAttribute('aria-required'),hidden:e.hidden,
     disabled:e.disabled||e.getAttribute('aria-disabled')==='true',multiple:false,
     accept:null,size_hint:'',options:[]});
 }
 return result;
} """
)


def label_key(text):
    return re.sub(r"\s+", " ", text.strip().rstrip("*:").strip()).casefold()


def structure_hash(schema):
    # ARIA snapshots include current values; retain them as evidence, not structural identity.
    stable = {k: v for k, v in schema.items() if k != "accessibility_sha256"}
    stable["fields"] = []
    for field in schema["fields"]:
        entry = {k: v for k, v in field.items() if k != "size_hint"}
        if field["type"] == "file":
            # A wrapper can include other controls' current display values. Preserve
            # enforceable size limits, not unrelated mutable dropdown text.
            entry["size_limits"] = re.findall(
                r"(\d+(?:\.\d+)?)\s*(MB|KB)\b", field.get("size_hint", ""), re.I
            )
        stable["fields"].append(entry)
    return digest(stable)


class GeneralForm:
    def __init__(
        self,
        page,
        facts,
        *,
        guard,
        consent_labels=(),
        adapter=None,
        interpreter=None,
        submit_label=None,
    ):
        self.page, self.facts, self.guard = page, facts, guard
        self.consent_labels = set(consent_labels)
        # Adapter maps exact normalized labels to approved fact IDs; never page-supplied code.
        self.adapter = adapter or {}
        self.interpreter = interpreter
        self.submit_label = submit_label
        self.steps = []
        self.previous_actions = []
        self.submission_started = False

    def inspect(self):
        gates = {
            'input[type="password"], input[autocomplete="one-time-code"]': "authentication_or_otp",
            'iframe[src*="captcha"], [class*="h-captcha"], [class*="g-recaptcha"], '
            'input[name*="captcha"], textarea[name*="captcha"]': "captcha_manual_required",
            "[data-assessment], [data-interview]": "assessment_candidate_required",
        }
        for selector, reason in gates.items():
            require(self.page.locator(selector).count() == 0, reason)
        forms = self.page.locator("form:visible")
        require(forms.count() == 1, "ambiguous_form_count")
        form = forms.first
        schema = form.evaluate(GENERAL_EXTRACT)
        # Accessibility snapshot is evidence only, never an action plan or instruction.
        schema["accessibility_sha256"] = digest(form.aria_snapshot())
        for f in schema["fields"]:
            f["visible"] = self._field(f).is_visible() if f.get("key") or f.get("name") else False
        return form, schema

    def _field(self, field):
        # Attribute values are escaped, never interpolated into JS or evaluated as code.
        import json

        attr, value = ("id", field["key"]) if field.get("key") else ("name", field.get("name"))
        require(bool(value), "unlabeled_field_identity")
        loc = self.page.locator("form:visible").locator(f"[{attr}={json.dumps(value)}]")
        require(loc.count() == 1, "ambiguous_field_identity")
        return loc

    def plan(self, schema):
        actions = []
        for f in schema["fields"]:
            mandatory = (
                bool(f.get("required"))
                or f.get("aria_required") == "true"
                or f.get("label", "").rstrip().endswith("*")
            )
            if f["type"] in {"submit", "button", "reset", "hidden"}:
                continue
            if not f["visible"] or f.get("disabled"):
                retained = any(
                    (old.get("key"), old.get("name")) == (f.get("key"), f.get("name"))
                    for old, _, _ in self.previous_actions
                )
                require(not mandatory or retained, "invisible_required_field")
                continue
            label = label_key(f.get("label", ""))
            require(bool(label), "unlabeled_form_field")
            require(
                f.get("aria_required") != "false" or not f.get("required"),
                "required_evidence_conflict",
            )
            require(not re.fullmatch(r"fax|company website|honeypot", label), "potential_honeypot")
            if f["type"] == "file":
                formats = {v.strip().lower() for v in (f.get("accept") or "").split(",")}
                require(
                    not f.get("multiple") and bool(formats & {".pdf", "application/pdf"}),
                    "unsupported_resume_upload",
                )
                require(re.search(r"resume|résumé|cv", label), "unknown_document_request")
                actions.append((f, "asset", None))
                continue
            if MANUAL_WORDS.search(label) or f["type"] in {"checkbox", "radio"}:
                if not mandatory and f["label"] not in self.consent_labels:
                    continue  # Leave optional personal declarations untouched, never infer consent.
                require(
                    f["label"] in self.consent_labels and f["type"] == "checkbox",
                    "new_declaration_or_consent",
                )
                actions.append((f, "check", True))
                continue
            matches = [
                key for key, names in ALIASES.items() if label in names and key in self.facts
            ]
            explicit = self.adapter.get(label)
            if explicit:
                matches = [explicit] if explicit in self.facts else []
            # Optional model may suggest only an already verified fact ID. Unknown semantic
            # equivalence still requires explicit adapter confirmation; suggestions are advisory.
            if len(matches) != 1 and self.interpreter:
                self.interpreter({"label": f["label"], "fact_ids": sorted(self.facts)})
            if not matches and not mandatory:
                continue  # No invented answer for an optional question.
            require(len(matches) == 1, "ambiguous_or_unsupported_question")
            value = self.facts[matches[0]]
            require(isinstance(value, str) and value.strip(), "unverified_candidate_fact")
            kind = f["type"]
            custom = f.get("role") == "combobox" and f["tag"] != "select"
            require(
                kind in {"text", "textarea", "email", "tel", "url", "date", "select-one"}
                or custom
                and kind == "combobox",
                "unsupported_control",
            )
            if custom:
                require(not f.get("multiple"), "multi_combobox_manual_required")
                actions.append((f, "combobox", value))
                continue
            if kind == "select-one":
                options = [o for o in f["options"] if o["value"] == value or o["text"] == value]
                require(len(options) == 1, "ambiguous_select_option")
                value = options[0]["value"]
            actions.append((f, "select" if kind == "select-one" else "fill", value))
        return actions

    def fill(self, *, asset, expected_asset_hash, max_steps=5):
        require(
            hashlib.sha256(asset["buffer"]).hexdigest() == expected_asset_hash
            and asset["buffer"].startswith(b"%PDF-")
            and len(asset["buffer"]) <= 5_000_000,
            "resume_integrity_changed",
        )
        require(1 <= max_steps <= 5, "invalid_step_budget")
        seen = set()
        for _ in range(max_steps):
            form, schema = self.inspect()
            signature = structure_hash(schema)
            require(signature not in seen, "navigation_did_not_progress")
            seen.add(signature)
            actions = self.plan(schema)  # Resolve every question before any mutation on this step.
            for f, action, value in actions:
                if action == "combobox":
                    with self.guard():
                        require(
                            structure_hash(self.inspect()[1]) == signature,
                            "form_changed_during_fill",
                        )
                    self._choose_combobox(self._field(f), value)
                    continue
                with self.guard():
                    require(
                        structure_hash(self.inspect()[1]) == signature, "form_changed_during_fill"
                    )
                    field = self._field(f)
                    if action == "asset":
                        sizes = re.findall(
                            r"(\d+(?:\.\d+)?)\s*(MB|KB)\b", f.get("size_hint", ""), re.I
                        )
                        if sizes:
                            limit = min(
                                float(n) * (1_000_000 if u.lower() == "mb" else 1000)
                                for n, u in sizes
                            )
                            require(len(asset["buffer"]) <= limit, "resume_exceeds_size_limit")
                        field.set_input_files(asset)
                    elif action == "check":
                        field.check()
                    elif action == "select":
                        field.select_option(value)
                    else:
                        field.fill(value)
            with self.guard():
                require(form.evaluate("f => f.checkValidity()"), "native_form_validation_failed")
                self._validate_values(actions, expected_asset_hash)
            # Only explicit non-submit next controls are eligible for automatic progression.
            next_buttons = form.get_by_role("button", name=re.compile(r"^(next|continue)$", re.I))
            if next_buttons.count():
                require(
                    next_buttons.count() == 1
                    and next_buttons.first.get_attribute("type") == "button",
                    "ambiguous_next_control",
                )
                self.steps.append({"schema_sha256": signature, "kind": "next"})
                self.previous_actions.extend(actions)
                with self.guard():
                    next_buttons.first.click(timeout=3000)
                continue
            name = self.submit_label or re.compile(
                r"^(submit|submit application|apply|apply now)$", re.I
            )
            submits = form.get_by_role("button", name=name, exact=True)
            require(submits.count() == 1, "ambiguous_submission_control")
            self.final_actions, self.final_schema = self.previous_actions + actions, signature
            # Earlier-step values must remain observable (e.g. hidden native controls).
            # Uninspectable server/JavaScript state needs a supported adapter or intervention.
            self._validate_values(self.final_actions, expected_asset_hash)
            self.asset_hash, self.submit_control = expected_asset_hash, submits.first
            preview = {
                "steps": self.steps,
                "schema_sha256": signature,
                "answers_sha256": digest(self.facts),
                "resume_sha256": expected_asset_hash,
            }
            return {**preview, "sha256": digest(preview)}
        raise BrowserBlocked("form_step_budget_exhausted")

    def _choose_combobox(self, field, value):
        import json

        require(field.get_attribute("aria-haspopup") in {None, "listbox"}, "unsupported_popup")
        with self.guard():
            field.click(timeout=3000)
        target = field.get_attribute("aria-controls")
        require(target and len(target.split()) == 1, "combobox_list_identity_required")
        choices = self.page.locator("[id=" + json.dumps(target) + "][role=listbox]")
        require(choices.count() == 1, "ambiguous_combobox_list")
        choices.wait_for(state="visible", timeout=3000)
        option = choices.get_by_role("option", name=value, exact=True)
        require(option.count() == 1 and option.is_enabled(), "combobox_option_unverified")
        with self.guard():
            option.click(timeout=3000)
        require(self._combobox_value(field) == value, "combobox_selection_unverified")

    @staticmethod
    def _combobox_value(field):
        return field.evaluate(
            "e => e.tagName==='INPUT' ? e.value : "
            "(e.getAttribute('aria-valuetext') || e.textContent).trim()"
        )

    def _validate_values(self, actions, asset_hash):
        for f, action, value in actions:
            field = self._field(f)
            if action == "asset":
                content = field.evaluate(
                    "async e => e.files.length===1 ? "
                    "[...new Uint8Array(await e.files[0].arrayBuffer())] : []"
                )
                require(
                    hashlib.sha256(bytes(content)).hexdigest() == asset_hash, "upload_value_changed"
                )
            elif action == "check":
                require(field.is_checked(), "declaration_value_changed")
            elif action == "combobox":
                require(self._combobox_value(field) == value, "final_combobox_value_changed")
            else:
                require(field.input_value() == value, "final_answer_changed")

    def submit_once(self, *, commit_intent, confirmation_selector, receipt_selector):
        require(not self.submission_started, "submission_already_attempted")
        with self.guard():
            require(structure_hash(self.inspect()[1]) == self.final_schema, "final_form_changed")
            self._validate_values(self.final_actions, self.asset_hash)
            for selector in (confirmation_selector, receipt_selector):
                existing = self.page.locator(selector)
                require(
                    existing.count() == 0
                    or (existing.count() == 1 and not existing.inner_text().strip()),
                    "preexisting_confirmation_not_submission_proof",
                )
        # Commit before the click. Any crash/error from this point must retain the reservation.
        commit_intent()
        self.submission_started = True
        with self.guard():
            self.submit_control.click(timeout=5000)
        confirmation = self.page.locator(confirmation_selector)
        receipt = self.page.locator(receipt_selector)
        # Normal asynchronous rendering is not a failed submission. Bound the wait, never
        # repeat the click, and retain uncertainty if either required proof fails to appear.
        confirmation.wait_for(state="visible", timeout=10000)
        receipt.wait_for(state="visible", timeout=3000)
        require(confirmation.count() == receipt.count() == 1, "submission_outcome_uncertain")
        text, receipt_id = confirmation.inner_text(), receipt.inner_text()
        require(bool(text.strip()) and bool(receipt_id.strip()), "submission_outcome_uncertain")
        evidence = {
            "url": self.page.url,
            "captured_at": datetime.now(UTC).isoformat(),
            "confirmation_text": text[:1000],
            "receipt_id": receipt_id[:200],
            "preview_schema_sha256": self.final_schema,
        }
        return {**evidence, "sha256": digest(evidence)}


class NetworkBoundary:
    """Finite campaign-approved destinations; mutations need a just-in-time ledger guard.

    Bind to a fresh context, block WebSockets/service workers/downloads/popups separately.
    No guessed private endpoints. Existing mock transport does not use this network class.
    """

    def __init__(
        self, destinations, *, guard, max_requests=60, monotonic=time.monotonic, sleep=time.sleep
    ):
        require(1 <= max_requests <= 100, "invalid_network_budget")
        self.destinations, self.guard = destinations, guard
        self.max_requests, self.requests, self.blocked = max_requests, 0, 0
        self.effect_requests = 0
        self.effects_enabled = False
        self.host_counts, self.last_request = {}, {}
        self.monotonic, self.sleep, self.began = monotonic, sleep, monotonic()

    def route(self, route):
        request = route.request
        now = datetime.now(UTC)
        host = urlsplit(request.url).hostname
        allowed = (
            self.requests < self.max_requests
            and self.host_counts.get(host, 0) < 20
            and self.monotonic() - self.began < 180
            and request.method in {"GET", "POST"}
            and any(d.permits(request.url, request.method, now) for d in self.destinations)
            and (request.method == "GET" or self.effects_enabled)
        )
        if not allowed:
            self.blocked += 1
            route.abort("blockedbyclient")
            return
        try:
            wait = max(0, 3 - (self.monotonic() - self.last_request.get(host, -100)))
            if wait:
                self.sleep(wait)
            with self.guard():
                self.requests += 1
                self.host_counts[host] = self.host_counts.get(host, 0) + 1
                self.last_request[host] = self.monotonic()
                if request.method != "GET":
                    self.effect_requests += 1
                route.continue_()
        except Exception:
            self.blocked += 1
            route.abort("blockedbyclient")
