"""B1 shared decisions: route veto, company contact history, and four-caller parity."""

# ruff: noqa: F401,F811
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.dashboard.aurora_assistant import enquiry_preview
from app.opportunities.identity import legacy_key
from app.opportunities.schemas import OpportunityQuery, SavedState
from app.opportunities.search import (
    BLOCKED_PORTAL_ROUTES,
    INCOMPATIBLE_DRAFT_PORTAL_ROUTES,
    draft_route_blocked,
    query_projected,
)
from app.opportunities.service import OpportunityService
from app.repositories.planning import PlanningState
from app.workbench import drafts, projection
from app.workbench.constraints import company_gate
from app.workbench.ranking import Spec, rank
from app.workbench.rules import Rule, simulate
from fastapi import HTTPException
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import ask, post

NOW = datetime(2026, 12, 22, 8, tzinfo=UTC)


def make_job(key="clean", company=None, **extra):
    return {
        **dict(
            company=company or ("Synthetic " + key),
            title="Backend Internship",
            location="Jaipur",
            work_mode="remote",
            application_url="https://example.invalid/" + key,
            source="greenhouse",
            board="lab",
            external_id=key,
            graduates=[2028],
            countries=["India"],
            compensation=dict(amount=30000, currency="INR", period="month"),
            description="Python FastAPI SQL",
            required_skills=["Python", "SQL"],
            observed_at=NOW.isoformat(),
            matching=[],
        ),
        **extra,
    }


def make_spec(**extra):
    return Spec(
        **{
            **dict(
                roles=["ai", "backend"],
                mode="remote",
                graduate=2028,
                amount=25000,
                country="India",
            ),
            **extra,
        }
    )


def make_ledger():
    cutoff = NOW - timedelta(days=30)
    return {
        "aliases": {"recentalias": "recentcanon"},
        "companies": {
            "synthetic clean": {
                "from": cutoff.isoformat(),
                "until": NOW.isoformat(),
                "complete": True,
                "events": [],
            },
            "recentcanon": {
                "from": cutoff.isoformat(),
                "until": NOW.isoformat(),
                "complete": True,
                "events": [
                    {
                        "kind": "verified_sent",
                        "company": "recentalias",
                        "at": (NOW - timedelta(days=5)).isoformat(),
                    }
                ],
            },
            "synthetic suppressed": {
                "from": cutoff.isoformat(),
                "until": NOW.isoformat(),
                "complete": True,
                "suppressed": True,
                "events": [],
            },
            "synthetic partial": {
                "from": cutoff.isoformat(),
                "until": NOW.isoformat(),
                "complete": False,
                "events": [],
            },
        },
    }


@pytest.mark.parametrize(
    "override,expected_draft_blocked",
    [
        ({"route": "portal_only"}, True),
        ({"route": "unverified"}, True),
        ({"portal_route": {"route": "portal_only"}}, True),
        ({"portal_route": {"route": "hold_uncertain"}}, True),
        ({"portal_route": {"route": "restricted_skip"}}, True),
        ({"route": "email", "portal_route": {"route": "assisted"}}, False),
        ({"route": "invited_email", "portal_route": {"route": "assisted"}}, False),
    ],
)
def test_route_veto_blocks_incompatible_routes_uniformly(override, expected_draft_blocked):
    job = make_job(**override)
    assert draft_route_blocked(job) is expected_draft_blocked

    def reply(text, kind="Information", rows=None, source="Local"):
        return {"text": text, "aurora_kind": kind}

    preview = enquiry_preview(job, {"activeResume": None}, reply)
    assert (preview["aurora_kind"] == "Blocked") is expected_draft_blocked

    req = drafts.Request(version=1, key=legacy_key(job), kind="enquiry")
    if expected_draft_blocked:
        with pytest.raises(HTTPException) as exc:
            drafts.prepare(req, job, None, {})
        assert exc.value.status_code == 422
    else:
        assert drafts.prepare(req, job, None, {})["status"] == "review"

    rule = Rule(hour=8, steps=["find", "draft"], spec=make_spec())
    sim = simulate(rule, [job], None, {}, NOW, make_ledger())
    if expected_draft_blocked:
        assert sim["content"] == []
        assert len(sim["review"]) == 1
    else:
        assert len(sim["content"]) == 1


@pytest.mark.parametrize("bad_portal", sorted(BLOCKED_PORTAL_ROUTES))
def test_planning_query_and_draft_veto_share_blocked_portal_routes(bad_portal):
    assert bad_portal in INCOMPATIBLE_DRAFT_PORTAL_ROUTES
    row = make_job(
        relevant=True,
        portal_route={"route": bad_portal},
        matching=[
            {
                "track": "summer_2027",
                "application_policy": {
                    "eligibility": "eligible",
                    "preparation_permitted": True,
                    "hard_conflicts": [],
                    "score": 80,
                },
            }
        ],
    )
    found = query_projected([row], OpportunityQuery(view="planning"), state=SavedState(), now=NOW)
    assert found.items == []


@pytest.mark.parametrize(
    "bad_state", [{"stale": True}, {"closed": True}, {"link_status": "removed"}]
)
def test_rules_simulate_vetoes_stale_closed_and_removed_for_drafts(bad_state):
    job = make_job(route="email", accepts_enquiries=True, **bad_state)
    rule = Rule(hour=8, steps=["find", "draft"], spec=make_spec())
    sim = simulate(rule, [job], None, {}, NOW, make_ledger())
    assert sim["content"] == []


def test_company_gate_and_rank_match_without_mutating_inputs():
    clean = make_job("clean", company="Synthetic Clean")
    recent = make_job("recent", company="RecentAlias")
    suppressed = make_job("suppressed", company="Synthetic Suppressed")
    partial = make_job("partial", company="Synthetic Partial")
    jobs = [clean, recent, suppressed, partial]
    ledger = make_ledger()
    before_jobs = deepcopy(jobs)
    before_ledger = deepcopy(ledger)

    # With lookback=30, recent is excluded via alias; suppressed and partial are held.
    ranked = rank(jobs, make_spec(lookback=30), [], NOW, ledger)
    assert [x["key"] for x in ranked["matches"]] == [legacy_key(clean)]
    assert [x["key"] for x in ranked["excluded"]] == [legacy_key(recent)]
    assert {x["key"] for x in ranked["review"]} == {legacy_key(suppressed), legacy_key(partial)}

    # Even with lookback=0, suppressed company stays held while partial/recent are allowed.
    no_lookback = rank(jobs, make_spec(lookback=0), [], NOW, ledger)
    assert legacy_key(suppressed) in {x["key"] for x in no_lookback["review"]}
    assert legacy_key(suppressed) not in {x["key"] for x in no_lookback["matches"]}
    assert legacy_key(clean) in {x["key"] for x in no_lookback["matches"]}

    # Legacy dict[str, datetime] compatibility remains intact.
    legacy_contacts = {"recentalias": NOW - timedelta(days=5)}
    legacy_ranked = rank([clean, recent], make_spec(lookback=30), [], NOW, legacy_contacts)
    assert [x["key"] for x in legacy_ranked["excluded"]] == [legacy_key(recent)]
    assert [x["key"] for x in legacy_ranked["matches"]] == [legacy_key(clean)]

    # Direct company_gate export matches projection.company_gate.
    assert projection.company_gate is company_gate
    assert jobs == before_jobs and ledger == before_ledger

    # Injected OpportunityService stays pure and side-effect free.
    calls = []
    service = OpportunityService(lambda: calls.append(1) or [], clock=lambda: NOW)
    assert service.query(OpportunityQuery()).items == [] and calls == [1]


@pytest.mark.integration
def test_shared_history_across_discover_ranking_assistant_and_rules(connected):
    clean = make_job("clean", company="Synthetic Clean", observed_at=datetime.now(UTC).isoformat())
    recent = make_job("recent", company="RecentAlias", observed_at=datetime.now(UTC).isoformat())
    suppressed = make_job(
        "suppressed", company="Synthetic Suppressed", observed_at=datetime.now(UTC).isoformat()
    )
    partial = make_job(
        "partial", company="Synthetic Partial", observed_at=datetime.now(UTC).isoformat()
    )
    connected.app.state.catalog = [clean, recent, suppressed, partial]

    now = datetime.now(UTC)
    cutoff = now - timedelta(days=30)
    history = {
        "aliases": {"recentalias": "recentcanon"},
        "companies": {
            "synthetic clean": {
                "from": cutoff.isoformat(),
                "until": (now + timedelta(hours=1)).isoformat(),
                "complete": True,
                "events": [],
            },
            "recentcanon": {
                "from": cutoff.isoformat(),
                "until": (now + timedelta(hours=1)).isoformat(),
                "complete": True,
                "events": [
                    {
                        "kind": "verified_sent",
                        "company": "recentalias",
                        "at": (now - timedelta(days=5)).isoformat(),
                    }
                ],
            },
            "synthetic suppressed": {
                "from": cutoff.isoformat(),
                "until": (now + timedelta(hours=1)).isoformat(),
                "complete": True,
                "suppressed": True,
                "events": [],
            },
            "synthetic partial": {
                "from": cutoff.isoformat(),
                "until": (now + timedelta(hours=1)).isoformat(),
                "complete": False,
                "events": [],
            },
        },
    }
    with connected.app.state.sessions.begin() as s:
        s.add(PlanningState(id="automation-history", version=1, data=history))

    prompt = (
        "Find remote AI or backend internships open to India for 2028 graduates "
        "paying at least ₹25,000 per month excluding companies contacted in the last 30 days"
    )
    spec = make_spec(lookback=30).model_dump()

    # 1. Discover
    found = post(connected, "search", text=prompt)
    assert [r["id"] for r in found["items"]] == [legacy_key(clean)]

    # 2. Ranking + saved search
    ranked = post(connected, "ranking", spec=spec, save_as="B1")
    saved = connected.get(ROOT + "/ranking").json()["saved"]["B1"]
    assert [x["key"] for x in ranked["matches"]] == [legacy_key(clean)]
    assert [x["key"] for x in ranked["excluded"]] == [legacy_key(recent)]
    assert {x["key"] for x in ranked["review"]} == {legacy_key(suppressed), legacy_key(partial)}

    # 3. Automation rule preview using the exact same saved spec
    preview = post(
        connected, "rules", action="preview", rule=dict(hour=8, steps=["find"], spec=saved)
    )
    assert [x["key"] for x in preview["matches"]] == [legacy_key(clean)]
    assert [x["key"] for x in preview["excluded"]] == [legacy_key(recent)]
    assert {x["key"] for x in preview["review"]} == {legacy_key(suppressed), legacy_key(partial)}
    assert preview["sends"] == 0

    # 4. Assistant
    reply = ask(connected, prompt)
    assert reply["roleKeys"] == [legacy_key(clean)]
