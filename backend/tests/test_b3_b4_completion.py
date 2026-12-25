"""B3/B4 targeted regression checks: Studio missing evidence, rule contradictions, templates."""

from datetime import UTC, datetime

import pytest
from app.profiles import schemas as m
from app.workbench.rules import Rule, compile_request, simulate
from app.workbench.studio import missing_evidence

NOW = datetime(2026, 12, 22, 8, tzinfo=UTC)
BASE_PROMPT = (
    "Every weekday at 8 AM India time, find remote AI and backend internships "
    "open to students in India graduating in 2028. Require at least ₹25,000 per "
    "month. Prepare drafts for my best five matches and let me review them."
)


def make_job(**extra):
    return {
        **dict(
            company="Synthetic Lab",
            title="Backend Internship",
            location="Jaipur",
            work_mode="remote",
            application_url="https://example.invalid/backend",
            source="greenhouse",
            board="lab",
            external_id="one",
            graduates=[2028],
            countries=["India"],
            compensation=dict(amount=30000, currency="INR", period="month"),
            description="Python FastAPI SQL Kubernetes",
            required_skills=["Python", "SQL", "Kubernetes", "python"],
            matching=[],
        ),
        **extra,
    }


def make_fact(id_, kind, value, *, tech=()):
    project = m.Project(technologies=list(tech)) if kind == "project" else None
    return m.Fact(
        id=id_,
        kind=kind,
        value=value,
        source="user",
        status="confirmed",
        normalized=value.casefold(),
        updated_at=NOW,
        project=project,
    )


def test_studio_missing_evidence_excludes_unconfirmed_and_deduplicates():
    job = make_job()
    facts = [
        make_fact("f1", "skill", "Python"),
        make_fact("f2", "project", "API service", tech=["SQL"]),
    ]
    missing = missing_evidence(job, facts)
    assert missing == ["Kubernetes"]
    # Never mutates the original listing or adds missing items as confirmed.
    assert [f.value for f in facts] == ["Python", "API service"]


@pytest.mark.parametrize(
    "prompt",
    [
        BASE_PROMPT.replace("Every weekday", "Every weekday and daily"),
        BASE_PROMPT.replace("at 8 AM", "at 8 AM or 9 AM"),
        BASE_PROMPT.replace("best five", "best 3 and top 5"),
        BASE_PROMPT.replace("best five", "best 0"),
        BASE_PROMPT.replace("best five", "best 25"),
        BASE_PROMPT.replace("at 8 AM", "at 8:65 AM"),
        BASE_PROMPT.replace("remote", "remote and onsite"),
    ],
)
def test_compile_request_rejects_contradictions_and_invalid_bounds(prompt):
    with pytest.raises(ValueError):
        compile_request(prompt)


def test_compile_request_accepts_single_valid_schedule():
    rule = compile_request(BASE_PROMPT)
    assert rule.cadence == "weekday"
    assert rule.hour == 8 and rule.minute == 0 and rule.capacity == 5


def test_rule_templates_report_explicit_empty_and_prerequisite_states():
    job = make_job()
    # CV template without confirmed facts gives explicit guidance.
    cv_rule = Rule(hour=8, steps=["find", "cv"], spec=dict(roles=["backend"]))
    cv_sim = simulate(cv_rule, [job], None, {}, NOW)
    assert cv_sim["content"] == ["No confirmed CV facts. Confirm profile evidence in Studio."]
    assert cv_sim["sends"] == 0

    # Interview template states its calendar prerequisite explicitly.
    iv_rule = Rule(hour=8, steps=["find", "interview"], spec=dict(roles=["backend"]))
    iv_sim = simulate(iv_rule, [job], None, {}, NOW)
    assert iv_sim["content"] == ["Select a confirmed interview round and CV in Calendar."]

    # Watchlist template reports empty state explicitly when no notices exist.
    wl_rule = Rule(hour=8, steps=["watchlist"], spec={})
    wl_sim = simulate(wl_rule, [job], None, {}, NOW)
    assert wl_sim["content"] == ["No watched company changes recorded."]

    # Watchlist template surfaces recorded notices when present.
    wl_with_notice = simulate(
        wl_rule, [job], None, {"workbench": {"notices": [{"kind": "new_role"}]}}, NOW
    )
    assert wl_with_notice["content"] == ["new_role"]

    # Replies / followups stay held when monitoring is disconnected.
    for step in ("replies", "followups"):
        sim = simulate(Rule(hour=8, steps=[step], spec={}), [job], None, {}, NOW)
        assert sim["content"] == ["Monitoring disconnected. Follow-ups held."]
