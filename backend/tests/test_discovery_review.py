import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.applications.budgets import Limits, configure, reserve, usage
from app.applications.domain import ApplicationError
from app.applications.fixtures import scenario
from app.applications.preparation import Question
from app.matching.discovery_review import (
    ReviewListing,
    ReviewPackage,
    answers_for_review,
    approve_review,
    canonical_url,
    deduplicate,
    evaluate,
    persist_review,
    preferred_track,
    prepare_review,
    priority,
)
from app.matching.inputs import PrivateBundle
from app.matching.schemas import JobRequirements
from app.models import DiscoveryRun, Job
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from test_campaign_budgets import db  # noqa: F401


def sample(**updates):
    now = datetime.now(UTC)
    _, data = scenario(now)
    bundle = PrivateBundle.model_validate(data.bundle)
    bundle.campaign.track = "summer_2027"
    bundle.candidate.availability["summer_2027"] = bundle.candidate.availability.pop("summer")
    j = data.job.model_dump(mode="json") if hasattr(data.job, "model_dump") else data.job
    j = {**j, "requirements_reviewed": False, "degrees": ["bachelor"], "work_country": "India"}
    j["evidence"]["work_country"] = "Remote in India"
    j.update(updates)
    for k in updates:
        if k not in {"requirements_reviewed", "description"}:
            j["evidence"][k] = j["description"]
    listing = ReviewListing(
        source="official",
        board="synthetic",
        external_id=uuid4().hex,
        company="Synthetic Employer",
        title="Software Intern",
        location="India",
        source_url="https://employer.invalid/jobs/one",
        application_url="https://employer.invalid/jobs/one",
        observed_at=now,
        source_sha256="a" * 64,
        requirements=JobRequirements(**j),
        season="summer_2027",
        season_quote="2027",
        link_status="listed",
    )
    return listing, bundle, now


@pytest.mark.parametrize(
    "score,expected",
    [
        (100, "high_priority"),
        (80, "high_priority"),
        (79, "worth_applying"),
        (65, "worth_applying"),
        (64, "manual_review"),
        (50, "manual_review"),
        (49, "skip"),
        (0, "skip"),
    ],
)
def test_priority_boundaries(score, expected):
    assert priority(score) == expected


def test_campaign_preference_does_not_invent_summer_intake():
    listing, _, _ = sample(duration_months=6)
    assert preferred_track(listing) == "summer_2027"
    listing.season = None
    assert preferred_track(listing) == "six_month_remote"
    listing.requirements.duration_months = None
    assert preferred_track(listing) == "six_month_remote"
    listing.requirements.work_mode = "onsite"
    assert preferred_track(listing) == "summer_2027"


@pytest.mark.parametrize(
    "facts,reason",
    [
        ({"paid": False}, "unpaid"),
        ({"degrees": ["phd"]}, "advanced_degree_required"),
        ({"graduation_years": [2027]}, "graduation_year_mismatch"),
        ({"remote_countries": ["United States"]}, "remote_country_excluded"),
        ({"hours_per_week": 40}, "hours_per_week_exceeds_availability"),
        ({"is_open": False}, "closed"),
        ({"start": "2027-05-01"}, "start_before_available"),
    ],
)
def test_numeric_alignment_never_overrides_hard_failure(facts, reason):
    listing, bundle, now = sample(**facts)
    result = evaluate(listing, bundle, now.date())
    assert result["eligibility"] == "ineligible" and result["action"] == "skip"
    assert reason in result["hard_failures"] and not result["submission_authorized"]
    with pytest.raises(ValueError):
        prepare_review(listing, bundle, result, [], None, b"", now)


def test_unknown_visa_dates_history_stay_unknown_and_legacy_gate_preserved():
    listing, b, now = sample(
        work_country="United States", start=None, end=None, hours_per_week=None
    )
    r = evaluate(listing, b, now.date())
    assert r["eligibility"] == "uncertain" and r["legacy_score"] is None
    assert {
        "work_authorization_and_sponsorship_unconfirmed",
        "employer_exact_dates",
        "human_requirement_review",
        "live_application_history_unchecked",
    } <= set(r["unknowns"])


def test_remote_exception_and_onsite_six_month_gate():
    listing, b, now = sample(work_mode="onsite", duration_months=6)
    b.campaign.track = "six_month_remote"
    assert "six_month_campaign_requires_remote" in evaluate(listing, b, now.date())["hard_failures"]
    listing.remote_conditional_quote = listing.requirements.description
    r = evaluate(listing, b, now.date())
    assert r["eligibility"] == "uncertain"
    assert "remote_exception_requires_employer_confirmation" in r["unknowns"]


def test_evidence_and_human_review_cannot_be_forged_by_discovery():
    listing, _, _ = sample()
    d = listing.model_dump(mode="json")
    d["requirements"]["requirements_reviewed"] = True
    with pytest.raises(ValidationError):
        ReviewListing.model_validate(d)
    d["requirements"]["requirements_reviewed"] = False
    d["requirements"]["evidence"].pop("paid")
    d["requirements"]["paid"] = False
    with pytest.raises(ValidationError):
        ReviewListing.model_validate(d)


def test_canonicalization_retains_requisition_and_track_identity():
    assert (
        canonical_url("https://EXAMPLE.invalid/job/?gh_jid=123&utm_source=x&gh_src=y")
        == "https://example.invalid/job?gh_jid=123"
    )
    assert canonical_url("https://example.invalid/apply?track=ai") != canonical_url(
        "https://example.invalid/apply?track=backend"
    )
    listing, _, _ = sample()
    alias = listing.model_copy(update={"external_id": "crosspost", "source": "repository"})
    unique, groups = deduplicate([listing, alias])
    assert len(unique) == 1 and groups[0]["observations"] == 2
    other = listing.model_copy(update={"application_url": "https://employer.invalid/jobs/two"})
    assert len(deduplicate([listing, other])[0]) == 2


@pytest.mark.parametrize(
    "url",
    [
        "http://example.invalid/x",
        "https://user:pass@example.invalid/x",
        "https://localhost/x",
        "https://example.invalid:444/x",
        "javascript:alert(1)",
    ],
)
def test_invalid_public_urls(url):
    with pytest.raises(ValueError):
        canonical_url(url)


def test_preparation_keeps_personal_and_adaptable_answers_unfilled():
    _, b, _ = sample()
    answers = answers_for_review(
        b,
        [
            Question(key="a", text="What tools do you use?"),
            Question(key="b", text="Why this company?"),
            Question(key="c", text="Can you certify this?"),
            Question(key="d", text="Do you require sponsorship?", candidate_field="degree"),
        ],
    )
    assert answers[0].text == "I use Python and SQL."
    assert all(a.text is None and a.blocker for a in answers[1:])


def test_package_hash_version_owner_resume_and_no_action_binding():
    listing, b, now = sample()
    r = evaluate(listing, b, now.date())
    asset = b"synthetic-pdf"
    resume = {"family": "sde", "status": "verified", "sha256": hashlib.sha256(asset).hexdigest()}
    p = prepare_review(listing, b, r, [], resume, asset, now)
    assert approve_review(p, p.package_hash, 1, "manual")["scope"] == "review_only"
    for owner, version, hash_value in [
        ("bear", 1, p.package_hash),
        ("manual", 2, p.package_hash),
        ("manual", 1, "b" * 64),
    ]:
        with pytest.raises(ValueError):
            approve_review(p, hash_value, version, owner)
    p.answers = answers_for_review(b, [Question(key="a", text="What tools do you use?")])
    with pytest.raises(ValueError):
        approve_review(p, p.package_hash, 1, "manual")
    with pytest.raises(ValueError):
        prepare_review(listing, b, r, [], resume, asset + b"changed", now)
    with pytest.raises(ValueError):
        prepare_review(listing, b, {**r, "advisory_score": 99}, [], resume, asset, now)
    with pytest.raises(ValueError):
        prepare_review(listing, b, r, [], {**resume, "family": "ai"}, asset, now)
    with pytest.raises(ValidationError):
        ReviewPackage.model_validate({**p.model_dump(), "submission_authorized": True})
    missing = prepare_review(listing, b, r, [], None, b"", now)
    assert "appropriate_verified_resume_missing" in missing.blockers


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://localhost/careerpilot",
        "postgresql://localhost/careerpilot_integration_sandbox",
        "postgresql://remote.invalid/careerpilot_discovery_review",
        "sqlite:///careerpilot_test",
    ],
)
def test_review_db_isolation(url):
    session = SimpleNamespace(get_bind=lambda: SimpleNamespace(url=make_url(url)))
    with pytest.raises(ValueError):
        persist_review(session, [], {}, datetime.now(UTC))


@pytest.mark.integration
def test_concurrent_review_ingestion_and_replay(db):  # noqa: F811
    listing, _, now = sample()
    report = {"mode": "synthetic-test", "key": listing.external_id}

    def worker(_):
        with db.begin() as s:
            return persist_review(s, [listing], report, now)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(4)))
    assert sum(r["inserted"] for r in results) == 1 and sum(r["replay"] for r in results) == 3
    with db() as s:
        assert (
            s.scalar(
                select(func.count()).select_from(Job).where(Job.external_id == listing.external_id)
            )
            == 1
        )
        assert s.get(DiscoveryRun, results[0]["run_id"]).counts == report


@pytest.mark.integration
@pytest.mark.parametrize(
    "kind,limit", [("eligibility", 200), ("preparation", 50), ("submission", 30), ("outreach", 10)]
)
def test_exact_proposed_limits_and_replay_with_synthetic_work(db, kind, limit):  # noqa: F811
    key = "sandbox-" + uuid4().hex
    now = datetime(2026, 12, 2, 12, tzinfo=UTC)
    with db.begin() as s:
        configure(s, key, Limits())
        for i in range(limit):
            reserve(s, key, kind, "synthetic-" + str(i), "careerpilot", now)
        first = reserve(s, key, kind, "synthetic-0", "careerpilot", now)
        assert first.id == reserve(s, key, kind, "synthetic-0", "careerpilot", now).id
        assert usage(s, key, kind, "2026-12-02") == limit
    with pytest.raises(ApplicationError, match="exhausted"):
        with db.begin() as s:
            reserve(s, key, kind, "synthetic-over-limit", "careerpilot", now)
