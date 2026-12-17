"""Pure, exact campaign scope checks. A configuration is never an activation."""

import re
from datetime import datetime, timedelta
from string import Formatter
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import AwareDatetime, Field, model_serializer, model_validator

from app.applications.domain import ApplicationError, digest
from app.matching.schemas import StrictModel

SHA = r"^[a-f0-9]{64}$"
ACTIONS = Literal["discover", "evaluate", "prepare", "apply", "outreach", "monitor", "report"]
ROLE_FAMILIES = {
    "ai_engineering": r"\bai\b|artificial intelligence|applied ai|generative|\bllm\b|agent",
    "machine_learning": r"machine learning|deep learning|\bml\b",
    "software_engineering": r"software|\bsde\b|backend|full.?stack|developer",
    "data_science": r"data scien",
}


def require(value, reason):
    if not value:
        raise ApplicationError(reason)


class Destination(StrictModel):
    origin: str
    path_prefix: str
    policy_evidence_sha256: str = Field(pattern=SHA)
    policy_expires_at: AwareDatetime
    methods: list[Literal["GET", "POST"]] = Field(default_factory=lambda: ["GET"])

    @model_validator(mode="after")
    def safe(self):
        p = urlsplit(self.origin)
        if (
            p.scheme != "https"
            or not p.hostname
            or p.username
            or p.password
            or p.port
            or p.path
            or p.query
            or p.fragment
            or "*" in self.origin
            or not self.path_prefix.startswith("/")
            or ".." in self.path_prefix
            or "?" in self.path_prefix
            or "#" in self.path_prefix
        ):
            raise ValueError("exact_https_origin_and_path_required")
        return self

    def permits(self, url, method, now):
        p = urlsplit(url)
        path = unquote(p.path)
        prefix = self.path_prefix.rstrip("/")
        return (
            self.policy_expires_at > now
            and method in self.methods
            and not p.username
            and not p.password
            and not p.fragment
            and p.scheme + "://" + p.netloc == self.origin
            and ".." not in path
            and "\\" not in path
            and (path == prefix or path.startswith(prefix + "/"))
        )


class Manifest(StrictModel):
    campaign_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    candidate_ref: str
    candidate_snapshot_sha256: str = Field(pattern=SHA)
    availability_sha256: str = Field(pattern=SHA)
    starts_at: AwareDatetime
    expires_at: AwareDatetime
    actions: list[ACTIONS]
    roles: list[str] = Field(min_length=1)
    locations: list[str] = Field(min_length=1)
    resume_hashes: dict[Literal["ai", "sde"], str]
    # Key is the verified answer identifier; value hashes the exact rendered answer.
    answer_hashes: dict[str, str]
    # Explicit consent is scoped to employer origin and exact question text hash.
    consents: dict[str, list[str]] = Field(default_factory=dict)
    destinations: list[Destination] = Field(min_length=1, max_length=100)
    evaluation_limit: int = Field(default=200, ge=0, le=200)
    preparation_limit: int = Field(default=50, ge=0, le=50)
    application_limit: int = Field(default=30, ge=0, le=30)
    outreach_limit: int = Field(default=10, ge=0, le=30)
    outreach_weekdays_only: bool = True
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"
    application_budget_scope: Literal["careerpilot_prospective_only"] = (
        "careerpilot_prospective_only"
    )
    unknown_external_activity_resolved: Literal[False] = False
    owner: Literal["careerpilot"] = "careerpilot"
    mode: Literal["local_verification", "production"] = "local_verification"
    outreach_account_sha256: str | None = Field(default=None, pattern=SHA)
    verified_contact_hashes: list[str] = Field(default_factory=list)
    adapter_hashes: dict[str, str] = Field(default_factory=dict)
    answer_templates: dict[str, str] = Field(default_factory=dict)
    followup_policy: dict | None = None
    outreach_resume_hashes: list[str] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def preserve_prior_manifests(self, handler):
        value = handler(self)
        if self.followup_policy is None:
            value.pop("followup_policy", None)
        if not self.outreach_resume_hashes:
            value.pop("outreach_resume_hashes", None)
        if self.outreach_weekdays_only:
            value.pop("outreach_weekdays_only", None)  # Preserve historical grant hashes.
        return value

    @model_validator(mode="after")
    def valid(self):
        if not set(self.outreach_resume_hashes) <= set(self.resume_hashes.values()):
            raise ValueError("outreach_resume_must_be_verified_campaign_asset")
        legacy_followup_policy = {
            "days_from_original": [4, 9],
            "max_followups": 2,
            "weekday_only": self.outreach_weekdays_only,
            "hour_start_ist": 9,
            "hour_end_ist": 18,
            "monitor_max_age_seconds": 300,
            "max_per_cycle": 1,
            "within_total_outreach_limit": True,
        }
        acceptance_followup_policy = {
            **legacy_followup_policy,
            "delivery_basis": "gmail_acceptance_and_current_clear_thread",
        }
        if self.followup_policy is not None and self.followup_policy not in (
            legacy_followup_policy,
            acceptance_followup_policy,
        ):
            raise ValueError("unsupported_followup_policy")
        if not timedelta(0) < self.expires_at - self.starts_at <= timedelta(days=31):
            raise ValueError("campaign_window_maximum_31_days")
        hashes = [
            *self.resume_hashes.values(),
            *self.answer_hashes.values(),
            *self.verified_contact_hashes,
            *(h for v in self.consents.values() for h in v),
        ]
        if any(len(h) != 64 or any(c not in "0123456789abcdef" for c in h) for h in hashes):
            raise ValueError("invalid_scope_hash")
        if len(self.actions) != len(set(self.actions)) or not self.resume_hashes:
            raise ValueError("invalid_campaign_scope")
        for template in self.answer_templates.values():
            if len(template) > 5000:
                raise ValueError("template_too_long")
            for _, field, spec, conversion in Formatter().parse(template):
                if field is not None and (field not in self.answer_hashes or spec or conversion):
                    raise ValueError("template_must_reference_verified_fact_ids")
        return self

    def fingerprint(self):
        return digest(self.model_dump(mode="json"))

    def check(self, action, now):
        require(self.starts_at <= now < self.expires_at, "campaign_expired_or_not_started")
        require(action in self.actions, "campaign_action_not_allowed")


class ApplicationScope(StrictModel):
    candidate_ref: str
    candidate_snapshot_sha256: str = Field(pattern=SHA)
    availability_sha256: str = Field(pattern=SHA)
    role: str
    location: str
    url: str
    resume_family: Literal["ai", "sde"]
    resume_sha256: str = Field(pattern=SHA)
    answers: dict[str, str]
    answer_recipes: dict[str, dict] = Field(default_factory=dict)
    declarations: list[str] = Field(default_factory=list)
    eligibility: Literal["eligible", "ineligible", "uncertain"]
    mandatory_unknowns: list[str] = Field(default_factory=list)
    duplicate_clearance_sha256: str = Field(pattern=SHA)
    duplicate_checked_at: AwareDatetime
    package_sha256: str = Field(pattern=SHA)


def validate_application(manifest: Manifest, scope: ApplicationScope, now: datetime):
    manifest.check("apply", now)
    require(scope.candidate_ref == manifest.candidate_ref, "candidate_outside_campaign")
    require(
        scope.candidate_snapshot_sha256 == manifest.candidate_snapshot_sha256,
        "candidate_snapshot_changed",
    )
    require(scope.availability_sha256 == manifest.availability_sha256, "availability_changed")
    role_allowed = scope.role in manifest.roles or (
        re.search(r"\bintern(?:ship)?\b", scope.role, re.I)
        and any(
            f in ROLE_FAMILIES and re.search(ROLE_FAMILIES[f], scope.role, re.I)
            for f in manifest.roles
        )
    )
    require(
        role_allowed and scope.location in manifest.locations,
        "role_or_location_outside_campaign",
    )
    require(
        any(d.permits(scope.url, "GET", now) for d in manifest.destinations),
        "destination_not_permitted",
    )
    require(
        manifest.resume_hashes.get(scope.resume_family) == scope.resume_sha256,
        "resume_not_authorized",
    )
    require(
        scope.eligibility == "eligible" and not scope.mandatory_unknowns,
        "mandatory_eligibility_unresolved",
    )
    require(
        timedelta(0) <= now - scope.duplicate_checked_at <= timedelta(hours=1),
        "duplicate_clearance_stale",
    )
    for key, value in scope.answers.items():
        valid = manifest.answer_hashes.get(key) == digest(value)
        if not valid and key in scope.answer_recipes:
            recipe = scope.answer_recipes[key]
            valid = (
                render_answer(manifest, recipe.get("template"), recipe.get("facts", {})) == value
            )
        require(valid, "unsupported_candidate_answer")
    p = urlsplit(scope.url)
    consent_scope = manifest.consents.get(p.scheme + "://" + p.netloc, [])
    require(
        all(digest(v) in consent_scope for v in scope.declarations), "new_declaration_or_consent"
    )
    return {
        "authority": "campaign",
        "campaign_id": manifest.campaign_id,
        "manifest_sha256": manifest.fingerprint(),
        "package_sha256": scope.package_sha256,
        "scope_sha256": digest(scope.model_dump(mode="json")),
    }


def render_answer(manifest, template_id, facts):
    template = manifest.answer_templates.get(template_id)
    require(template is not None, "answer_template_not_authorized")
    require(
        all(manifest.answer_hashes.get(k) == digest(v) for k, v in facts.items()),
        "unsupported_candidate_answer",
    )
    required = {f for _, f, _, _ in Formatter().parse(template) if f is not None}
    require(required == set(facts), "answer_template_fact_mismatch")
    return template.format_map(facts)
