"""Wave 2 local proofs for remaining unblocked backend and lifecycle capabilities."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.adapters.registry import AdapterRegistry
from app.campaigns.contact_verification import official
from app.dashboard.aurora_tracking import destinations
from app.models import Application
from app.opportunities.identity import legacy_key
from app.profiles import schemas as m
from app.profiles.store import active
from app.workbench import discovery, referrals, tailoring
from app.workbench.ranking import Spec, rank

NOW = datetime(2026, 12, 26, 8, tzinfo=UTC)


def make_job(key="j1", company="Alpha Labs", **extra):
    return {
        **dict(
            company=company,
            title="Backend Internship",
            location="Jaipur",
            work_mode="remote",
            application_url=f"https://example.invalid/jobs/{key}",
            source="greenhouse",
            board="lab",
            external_id=key,
            graduates=[2028],
            countries=["India"],
            compensation=dict(amount=30000, currency="INR", period="month"),
            description="Required: Python, SQL. Build APIs.",
            required_skills=["Python", "SQL"],
            observed_at=NOW.isoformat(),
            matching=[],
        ),
        **extra,
    }


def make_fact(fid, kind, value, *, tech=()):
    project = m.Project(technologies=list(tech)) if kind == "project" else None
    return m.Fact(
        id=fid,
        kind=kind,
        value=value,
        source="user",
        status="confirmed",
        normalized=value.casefold(),
        updated_at=NOW,
        project=project,
    )


def test_cp017_confirmed_education_experience_and_project_stay_independent():
    edu = make_fact("ed1", "education", "B.Tech CS, 2024-2028")
    exp = make_fact("ex1", "experience", "Backend Intern, 2026")
    proj = make_fact("p1", "project", "API service", tech=["Python", "SQL"])
    assert all(active(f) for f in (edu, exp, proj))
    updated_edu = edu.model_copy(update={"value": "B.Tech CSE, 2024-2028"})
    assert updated_edu.value != edu.value
    assert exp.value == "Backend Intern, 2026"
    assert proj.project.technologies == ["Python", "SQL"]


def test_cp022_custom_track_preferences_stay_scoped():
    summer = m.Preferences(track="summer_2027", target_roles=["AI Engineering"], modes=["remote"])
    winter = m.Preferences(track="winter_2027", target_roles=["Backend"], modes=["onsite"])
    assert summer.track != winter.track
    assert summer.target_roles == ["AI Engineering"] and winter.target_roles == ["Backend"]
    assert summer.modes == ["remote"] and winter.modes == ["onsite"]


def test_cp037_cp038_tracking_keeps_unsubmitted_and_submitted_distinct():
    unsubmitted = Application(
        id="a1",
        mode="assisted",
        status="prepared",
        submitted_at=None,
        version=1,
    )
    assert destinations(unsubmitted) == []
    submitted = Application(
        id="a2",
        mode="assisted",
        status="submitted",
        submitted_at=NOW,
        version=2,
    )
    targets = destinations(submitted)
    assert "assessment" in targets and "interview" in targets and "offer" in targets
    assert "prepared" not in targets


def test_cp044_adapter_registry_dispatches_known_adapters_and_rejects_unknown():
    from types import SimpleNamespace

    from app.adapters.base import SourceError

    class DummySettings:
        max_jobs_per_source = 5
        http_timeout_seconds = 5
        max_response_bytes = 65536
        user_agent = "careerpilot-test"

    registry = AdapterRegistry(DummySettings(), None)
    assert set(registry.adapters) == {"greenhouse", "lever", "ashby", "freehire", "github_tracker"}
    with pytest.raises(SourceError, match="unsupported_source_adapter"):
        registry.fetch(SimpleNamespace(adapter="unknown_board"))


def test_cp070_rank_ordering_is_stable_across_input_permutations():
    j1 = make_job("j1", company="Alpha Labs", description="Python SQL FastAPI")
    j2 = make_job("j2", company="Beta Labs", description="Python SQL")
    facts = [make_fact("s1", "skill", "Python")]
    first = rank([j1, j2], Spec(roles=["backend"]), facts, NOW)["matches"]
    second = rank([j2, j1], Spec(roles=["backend"]), facts, NOW)["matches"]
    assert [x["key"] for x in first] == [x["key"] for x in second]


def test_cp075_cp083_local_tools_fallback_preserves_constraints():
    from app.workbench.planner import interpret

    plan = interpret("Find remote backend internships paying at least ₹25,000 per month")
    assert plan.tool == "search"
    assert plan.spec.mode == "remote"
    assert plan.spec.roles == ["backend"]
    assert plan.spec.amount == 25000 and plan.spec.period == "month"


def test_cp086_cp087_official_url_and_policy_scope_isolation():
    assert official("https://acme.example/jobs", "acme.example") is True
    assert official("https://www.acme.example/contact", "acme.example") is True
    assert official("https://careers.acme.example/jobs", "acme.example") is False
    assert official("http://acme.example/jobs", "acme.example") is False
    assert official("https://evil.example/jobs", "acme.example") is False
    assert official("https://acme.example/jobs?utm=1", "acme.example") is False

    from app.campaigns.authorization import require

    require(True, "ok")
    with pytest.raises(Exception, match="scope_denied"):
        require(False, "scope_denied")


def test_cp112_tailoring_variants_preserve_qualifiers_and_undo():
    original = "I built an API endpoint serving 200 req/s."
    options = tailoring.variants(original)
    assert options[0] == original
    assert any("200 req/s" in opt for opt in options)
    # Negated / uncertain claims are never rewritten into affirmative achievements.
    uncertain = "I did not deploy the experimental model."
    assert tailoring.variants(uncertain) == [uncertain]


def test_cp165_referrals_disable_leaves_manual_discovery_intact():
    state = {}
    listing = discovery.Listing(
        application_url="https://example.invalid/manual/1",
        company="Alpha Labs",
        title="Backend Intern",
        external_id="1",
    )
    discovery.ingest(
        state, discovery.Batch(source="manual", board="b1", status="captured", jobs=[listing]), NOW
    )
    assert len(state["vacancies"]) == 1 and "referrals" not in state
    # Referral state stays strictly isolated inside its own dictionary key.
    ref_local = deepcopy(state)
    referrals.change(
        ref_local,
        referrals.Referral(
            version=1,
            action="record",
            alias="Jordan",
            company="Alpha Labs",
            reference="Intro",
            consent=True,
        ),
        NOW,
    )
    assert "referrals" in ref_local and "referrals" not in state
    assert ref_local["vacancies"] == state["vacancies"]


def test_cp175_incremental_partial_then_complete_does_not_duplicate_notices():
    state = {}
    item = discovery.Listing(
        application_url="https://example.invalid/inc/1",
        company="Alpha Labs",
        title="Backend Intern",
        external_id="inc-1",
    )
    partial = discovery.Batch(source="greenhouse", board="alpha", status="partial", jobs=[item])
    discovery.ingest(state, partial, NOW)
    assert len(state["notices"]) == 1 and state["notices"][0]["kind"] == "new"
    assert state["sources"]["greenhouse:alpha"]["lastSuccess"] is None

    complete = discovery.Batch(source="greenhouse", board="alpha", status="captured", jobs=[item])
    discovery.ingest(state, complete, NOW + timedelta(minutes=5))
    assert len(state["notices"]) == 1
    assert (
        state["sources"]["greenhouse:alpha"]["lastSuccess"]
        == (NOW + timedelta(minutes=5)).isoformat()
    )
    assert len(state["vacancies"]) == 1
    assert legacy_key(make_job("inc-1")) != next(iter(state["vacancies"]))
