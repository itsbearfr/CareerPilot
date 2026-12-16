from datetime import UTC, datetime, timedelta

import pytest
from app.applications.domain import ApplicationError, digest
from app.campaigns.authorization import (
    ApplicationScope,
    Destination,
    Manifest,
    validate_application,
)


def objects(now=None):
    now = now or datetime.now(UTC)
    manifest = Manifest(
        campaign_id="synthetic-campaign",
        candidate_ref="sandbox-student",
        candidate_snapshot_sha256="a" * 64,
        availability_sha256="b" * 64,
        starts_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(days=1),
        actions=["discover", "evaluate", "prepare", "apply", "outreach", "monitor", "report"],
        roles=["Synthetic Software Intern"],
        locations=["India"],
        resume_hashes={"sde": "c" * 64},
        answer_hashes={"name": digest("Synthetic Student")},
        destinations=[
            Destination(
                origin="https://careers.example.invalid",
                path_prefix="/jobs",
                policy_evidence_sha256="d" * 64,
                policy_expires_at=now + timedelta(days=1),
                methods=["GET", "POST"],
            )
        ],
    )
    scope = ApplicationScope(
        candidate_ref=manifest.candidate_ref,
        candidate_snapshot_sha256="a" * 64,
        availability_sha256="b" * 64,
        role=manifest.roles[0],
        location="India",
        url="https://careers.example.invalid/jobs/1",
        resume_family="sde",
        resume_sha256="c" * 64,
        answers={"name": "Synthetic Student"},
        eligibility="eligible",
        duplicate_clearance_sha256="e" * 64,
        duplicate_checked_at=now,
        package_sha256="f" * 64,
    )
    return manifest, scope


def test_standing_scope_permits_distinct_internal_packages_without_human_approval():
    now = datetime.now(UTC)
    m, s = objects(now)
    first = validate_application(m, s, now)
    second = validate_application(m, s.model_copy(update={"package_sha256": "0" * 64}), now)
    assert first["manifest_sha256"] == second["manifest_sha256"]
    assert first["package_sha256"] != second["package_sha256"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("candidate_ref", "other"),
        ("candidate_snapshot_sha256", "0" * 64),
        ("availability_sha256", "0" * 64),
        ("role", "Senior Engineer"),
        ("location", "USA"),
        ("url", "https://careers.example.invalid.evil/jobs/1"),
        ("resume_sha256", "0" * 64),
        ("answers", {"name": "Invented"}),
        ("eligibility", "uncertain"),
        ("mandatory_unknowns", ["foreign_work_authorization"]),
        ("declarations", ["I agree to different privacy terms"]),
    ],
)
def test_out_of_scope_is_intervention(field, value):
    now = datetime.now(UTC)
    m, s = objects(now)
    with pytest.raises(ApplicationError):
        validate_application(m, s.model_copy(update={field: value}), now)


def test_consent_is_exact_and_employer_scoped():
    now = datetime.now(UTC)
    m, s = objects(now)
    text = "I consent to this employer processing this application."
    m.consents = {"https://careers.example.invalid": [digest(text)]}
    s.declarations = [text]
    validate_application(m, s, now)
    s.declarations = [text + " and sharing it with partners."]
    with pytest.raises(ApplicationError, match="consent"):
        validate_application(m, s, now)


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.example.invalid/jobs/1",
        "https://user@careers.example.invalid/jobs/1",
        "https://careers.example.invalid/jobsevil/1",
        "https://careers.example.invalid/jobs/%2e%2e/admin",
        "https://careers.example.invalid/jobs/1#fragment",
    ],
)
def test_destination_boundary(url):
    now = datetime.now(UTC)
    m, _ = objects(now)
    assert not m.destinations[0].permits(url, "GET", now)


def test_expired_and_missing_authorized_action():
    now = datetime.now(UTC)
    m, s = objects(now)
    with pytest.raises(ApplicationError, match="expired"):
        validate_application(m, s, now + timedelta(days=2))
    m.actions.remove("apply")
    with pytest.raises(ApplicationError, match="not_allowed"):
        validate_application(m, s, now)


def test_grounded_generation_and_role_family_scope():
    now = datetime.now(UTC)
    m, s = objects(now)
    m.roles = ["ai_engineering"]
    s.role = "Generative AI Engineering Intern"
    m.answer_templates = {"intro": "My name is {name}."}
    s.answers = {"motivation": "My name is Synthetic Student."}
    s.answer_recipes = {"motivation": {"template": "intro", "facts": {"name": "Synthetic Student"}}}
    validate_application(m, s, now)
    s.answer_recipes["motivation"]["facts"]["name"] = "Unverified Person"
    with pytest.raises(ApplicationError, match="unsupported"):
        validate_application(m, s, now)
