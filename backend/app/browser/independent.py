"""Attended Ethereal-style transport. Closed local reconstruction; external effects disabled.

Reuses application/attempt/budget/outbox/STOP/recovery; never the Bear pilot or a second ledger.
"""

import hashlib
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, Field

from app.applications.budgets import bound_budget, usage
from app.applications.domain import Owner, digest
from app.applications.preparation import Package, Question
from app.browser.control import control
from app.browser.fixtures import ORIGIN, portal_html, resume_bytes
from app.browser.local import EXTRACT, LocalBrowser, require
from app.browser.mock_portal import MockPortal
from app.matching.schemas import StrictModel
from app.models import Application, CampaignBudget

PORTAL = "ethereal_local"
URL = ORIGIN + "/ethereal-local"
BUDGET = "sandbox-independent-applications"
CONSENT = (
    "I agree to the Privacy Policy and consent to the synthetic employer storing "
    "my application details."
)
KEYS = {"name", "email", "phone", "role", "resume", "portfolio", "message", "consent", "website"}


class AttendedApproval(StrictModel):
    action: Literal["attended_local_submission"]
    owner: Literal["careerpilot"]
    application_id: str
    package_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    preview_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    consent_sha256: Literal[digest(CONSENT)]
    consent_accepted: Literal[True]
    human_attended: Literal[True]
    simulated: Literal[True]
    max_submissions: Literal[1] = 1
    expires_at: AwareDatetime


def set_baseline(
    session, *, outstanding: int | None, contained: bool, evidence: str, simulated: bool
):
    """Explicit synthetic cutover evidence only. Unknown is durable, never coerced to zero."""
    require(simulated is True and type(contained) is bool, "synthetic_baseline_required")
    require(
        outstanding is None or (type(outstanding) is int and 0 <= outstanding <= 10000),
        "invalid_legacy_count",
    )
    require(
        len(evidence) == 64 and all(c in "0123456789abcdef" for c in evidence),
        "evidence_hash_required",
    )
    c = control(session)
    c.generation += 1  # Changing evidence fences every older queued worker.
    c.history = [
        *c.history,
        {
            "kind": "independent_baseline",
            "outstanding": outstanding,
            "contained": contained,
            "evidence_sha256": evidence,
            "simulated": True,
            "at": datetime.now(UTC).isoformat(),
        },
    ]
    session.flush()


def baseline(session):
    c = control(session)
    return next((v for v in reversed(c.history) if v.get("kind") == "independent_baseline"), None)


def validate_attended(session, request, now, *, reserving):
    from app.browser.worker import need

    a = AttendedApproval.model_validate(request.get("attended_approval"))
    need(
        request["preview"]["portal"] == PORTAL and request.get("mock_approval") is not None,
        "attended_transport_required",
    )
    need(
        a.application_id == request["application_id"]
        and a.package_hash == request["package_hash"]
        and a.preview_hash == request["preview_hash"]
        and now < a.expires_at <= now + timedelta(minutes=30),
        "attended_approval_invalid",
    )
    b = baseline(session)
    need(b is not None and b["outstanding"] is not None, "legacy_capacity_unknown")
    need(b["contained"] and b["simulated"], "legacy_execution_uncontained")
    need(
        timedelta(0) <= now - datetime.fromisoformat(b["at"]) <= timedelta(minutes=30),
        "legacy_baseline_expired",
    )
    app = session.get(Application, request["application_id"])
    need(app is not None and app.owner == "careerpilot", "owner_mismatch")
    budget_id = bound_budget(session, app.campaign_ref)
    budget = session.get(CampaignBudget, budget_id) if budget_id else None
    need(budget is not None, "browser_shared_budget_required")
    from zoneinfo import ZoneInfo

    day = now.astimezone(ZoneInfo(budget.config["timezone"])).date().isoformat()
    # Existing transaction/STOP lock serializes this check with the canonical reserve call.
    used = usage(session, budget_id, "submission", day)
    need(
        used + b["outstanding"] + int(reserving) <= budget.config["submission"],
        "shared_capacity_exhausted",
    )


class AttendedPortal(MockPortal):
    """Owned anonymous Playwright context, exact loopback routes, synthetic in-memory PDF."""

    upload_field = "cv"

    def __init__(self, sessions=None, work=None, binding=None, *, destination=URL, gate="none"):
        require(destination == URL, "external_application_execution_disabled")
        req = work["request"] if work else {"gate": gate, "manual": False}
        LocalBrowser.__init__(self, "greenhouse", gate=req["gate"], manual=False)
        self.style, self.url = PORTAL, destination
        self.sessions, self.work, self.binding = sessions, work, binding
        self.post_count, self.armed, self.response = 0, False, None

    def document(self):
        shell = portal_html("greenhouse", self.gate)
        start, end = shell.index("<form"), shell.index("</form>") + len("</form>")
        form = (
            """<form action="/disabled-submit" method="post" enctype="multipart/form-data">
<label for="name">Full name *</label>
<input id="name" name="name" required>
<label for="email">Email *</label>
<input id="email" name="email" type="email" required>
<label for="phone">WhatsApp / Phone *</label>
<input id="phone" name="phone" type="tel" required>
<label for="role">Applying for</label>
<select id="role" name="role">
<option value="">Select</option>
<option>AI/ML Intern</option>
</select>
<label for="resume">CV: PDF, DOC or DOCX, up to 2 MB</label>
<input id="resume" name="cv" type="file" accept=".pdf,.doc,.docx" required>
<label for="portfolio">Portfolio / LinkedIn / GitHub</label>
<input id="portfolio" name="portfolio" type="url">
<label for="message">Tell us about yourself *</label>
<textarea id="message" name="message" required>
</textarea>
<label for="consent">"""
            + CONSENT
            + """</label>
<input id="consent" name="consent" type="checkbox" value="accepted" required>
<input id="website" name="website" type="text" hidden tabindex="-1">
<button type="submit">Submit synthetic application</button>
</form>"""
        )
        return shell[:start] + form + shell[end:]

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
        s = self.page.locator("form").evaluate(EXTRACT)
        require(
            s["action"] == ORIGIN + "/disabled-submit"
            and s["method"] == "post"
            and s["enctype"] == "multipart/form-data",
            "form_target_changed",
        )
        require(
            len(s["fields"]) == len(KEYS) and {f["key"] for f in s["fields"]} == KEYS,
            "unresolved_form_questions",
        )
        expected = {
            "name": "text",
            "email": "email",
            "phone": "tel",
            "role": "select-one",
            "resume": "file",
            "portfolio": "url",
            "message": "textarea",
            "consent": "checkbox",
            "website": "text",
        }
        require(
            all(
                f["type"] == expected[f["key"]] and not f["disabled"] and not f["multiple"]
                for f in s["fields"]
            ),
            "form_changed_since_preview",
        )
        require(
            next(f for f in s["fields"] if f["key"] == "consent")["label"] == CONSENT,
            "consent_changed",
        )
        return s

    def fill_preview(self, preview, expected_hash, now=None, *, effect_guard=nullcontext):
        now = now or datetime.now(UTC)
        require(
            preview["preview_sha256"]
            == expected_hash
            == digest({k: v for k, v in preview.items() if k != "preview_sha256"}),
            "preview_binding_changed",
        )
        require(
            preview["portal"] == PORTAL
            and preview["mode"] == "local_mock_preview"
            and preview["submission_authorized"] is False,
            "local_preview_only",
        )
        require(digest(self.schema()) == preview["schema_sha256"], "form_changed_since_preview")
        p = Package.model_validate(preview["package"])
        require(
            p.content_hash() == p.package_hash and p.expires_at > now and not p.blockers,
            "package_invalid_or_expired",
        )
        require(self.work is not None, "attended_approval_required")
        a = AttendedApproval.model_validate(self.work["request"].get("attended_approval"))
        require(
            a.package_hash == p.package_hash
            and a.preview_hash == expected_hash
            and a.expires_at > now,
            "attended_approval_invalid",
        )
        answers = {x.key: x.text for x in p.answers if x.blocker is None}
        require(
            set(answers) == {"name", "email", "phone", "role", "message"} and all(answers.values()),
            "unresolved_form_questions",
        )
        for key, value in answers.items():
            with effect_guard():
                if key == "role":
                    self.page.locator("#role").select_option(value)
                else:
                    self.page.locator("#" + key).fill(value)
        asset = resume_bytes(p.resume.family)
        require(
            len(asset) <= 2_000_000
            and hashlib.sha256(asset).hexdigest() == p.resume.sha256 == preview["resume_sha256"],
            "resume_integrity_changed",
        )
        with effect_guard():
            self.page.locator("#resume").set_input_files(
                {
                    "name": f"synthetic-{p.resume.family}.pdf",
                    "mimeType": "application/pdf",
                    "buffer": asset,
                }
            )
        with effect_guard():
            self.page.locator("#consent").check()
        self.final_validation()
        return {
            "invalid_fields": [],
            "blockers": [],
            "upload_verified": True,
            "submission_attempts": 0,
            "simulated": True,
        }

    def final_validation(self):
        p = self.work["request"]["preview"]
        require(digest(self.schema()) == p["schema_sha256"], "form_changed_since_preview")
        require(
            self.page.locator("form").evaluate("e=>e.checkValidity()"), "mock_validation_failure"
        )
        for a in p["package"]["answers"]:
            require(
                self.page.locator("#" + a["key"]).input_value() == a["text"],
                "mock_final_preview_changed",
            )
        require(self.page.locator("#consent").is_checked(), "personal_confirmation_required")
        require(
            not self.page.locator("#portfolio").input_value()
            and not self.page.locator("#website").input_value(),
            "unexpected_auxiliary_value",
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
        button = self.page.locator("button[type=submit]")
        require(
            button.count() == 1
            and button.is_enabled()
            and button.get_attribute("formaction") is None
            and button.get_attribute("formmethod") is None,
            "mock_submit_control_changed",
        )

    def expected_fields(self, preview):
        answers = {a["key"]: [a["text"]] for a in preview["package"]["answers"]}
        return {
            **answers,
            "cv": [f"synthetic-{preview['package']['resume']['family']}.pdf"],
            "resume_sha256": [preview["resume_sha256"]],
            "portfolio": [""],
            "website": [""],
            "consent": ["accepted"],
        }

    def capture_final_preview(self):
        self.final_validation()
        p = self.work["request"]["preview"]
        value = {
            "simulated": True,
            "owner": "careerpilot",
            "package_hash": p["package"]["package_hash"],
            "preview_hash": p["preview_sha256"],
            "resume_sha256": p["resume_sha256"],
            "fields": {
                a["key"]: self.page.locator("#" + a["key"]).input_value()
                for a in p["package"]["answers"]
            },
            "consent_accepted": self.page.locator("#consent").is_checked(),
            "captured_at": datetime.now(UTC).isoformat(),
        }
        value["sha256"] = digest(value)
        return value


def synthetic_preparation(now):
    """Verified fixture facts only; no imported candidate profile or private asset loader."""
    from app.applications.fixtures import scenario

    data, p = scenario(now)
    data.owner = Owner.CAREERPILOT
    data.company = "Synthetic Ethereal-style employer"
    data.title = "Synthetic AI/ML internship"
    data.application_url = "https://ethereal-fixture.invalid/ai-intern"
    values = {
        "Contact email": "synthetic@example.invalid",
        "Phone number": "+91 00000 00000",
        "Target role": "AI/ML Intern",
        "Introduction": (
            "I build Python projects. Synthetic candidate available for this local test."
        ),
    }
    doc = p.snapshots["application_answers"]
    old = doc["sha256"]
    doc["text"] += "\n" + "\n".join(values.values())
    doc["sha256"] = hashlib.sha256(doc["text"].encode()).hexdigest()

    def replace(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "snapshot_sha256" and x == old:
                    v[k] = doc["sha256"]
                else:
                    replace(x)
        elif isinstance(v, list):
            for x in v:
                replace(x)

    replace(p.bundle)
    ev = {"document_id": doc["document_id"], "snapshot_sha256": doc["sha256"], "quote": doc["text"]}
    for q, value in values.items():
        p.bundle["answers"].append(
            {
                "question": q,
                "category": "fact",
                "answer": {"value": value, "status": "verified", "evidence": [ev]},
            }
        )
    p.questions = [Question(key="name", text="Full name", candidate_field="full_name")] + [
        Question(key=k, text=q)
        for k, q in [
            ("email", "Contact email"),
            ("phone", "Phone number"),
            ("role", "Target role"),
            ("message", "Introduction"),
        ]
    ]
    p.resumes = [
        r.model_copy(update={"sha256": hashlib.sha256(resume_bytes(r.family)).hexdigest()})
        for r in p.resumes
    ]
    return data, p
