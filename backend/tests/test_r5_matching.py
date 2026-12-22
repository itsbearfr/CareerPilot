"""Synthetic checks of the shared search contract."""

# ruff: noqa: F401,F811
from datetime import UTC, datetime

import pytest
from app.opportunities.identity import legacy_key
from app.workbench.planner import interpret
from app.workbench.ranking import Spec, rank
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import ask, post

NOW = datetime(2026, 12, 22, 8, tzinfo=UTC)
PROMPT = (
    "Find remote AI or backend internships open to India "
    "for 2028 graduates paying at least ₹25,000 per month"
)


def job(n="one", **extra):
    return {
        **dict(
            company="Synthetic " + n,
            title="Backend Internship",
            location="Jaipur",
            work_mode="remote",
            application_url="https://example.invalid/" + n,
            source="greenhouse",
            board="lab",
            external_id=n,
            graduates=[2028],
            countries=["India"],
            compensation=dict(amount=30000, currency="INR", period="month"),
            description="Python FastAPI SQL",
            required_skills=["Python", "SQL"],
            matching=[],
        ),
        **extra,
    }


def spec(**extra):
    return Spec(
        **{
            **dict(
                roles=["ai", "backend"], mode="remote", graduate=2028, amount=25000, country="India"
            ),
            **extra,
        }
    )


def test_conflicting_country_evidence():
    blocked = job(eligible_countries=["US"])
    assert rank([blocked], spec(), [], NOW)["excluded"]


def test_minimum_range():
    pay = dict(min=25000, max=30000, currency="INR", period="month")
    assert rank([job(compensation=pay)], spec(), [], NOW)["matches"]


def test_personal_wording():
    assert interpret(PROMPT).spec.amount == 25000
    assert interpret(PROMPT + " preferably with Python").spec.preferred == ["python"]


@pytest.mark.integration
def test_four_callers(connected):
    good = job()
    connected.app.state.catalog = [good, job("us", countries=["US"]), job("unknown", countries=[])]
    found = post(connected, "search", text=PROMPT)
    assert [r["id"] for r in found["items"]] == [legacy_key(good)]
    query = spec().model_dump()
    result = post(connected, "ranking", spec=query, save_as="India")
    saved = connected.get(ROOT + "/ranking").json()["saved"]["India"]
    preview = post(
        connected, "rules", action="preview", rule=dict(hour=8, steps=["find"], spec=saved)
    )
    for page in (result, post(connected, "ranking", spec=saved), preview):
        assert [x["key"] for x in page["matches"]] == [legacy_key(good)]
        assert len(page["review"]) == len(page["excluded"]) == 1
    assert preview["sends"] == 0
    assert ask(connected, PROMPT)["roleKeys"] == [legacy_key(good)]


@pytest.mark.parametrize(
    "amount,unit,cc,bucket",
    [
        (30000, "month", "INR", "matches"),
        (25000, "month", "INR", "matches"),
        (24999, "month", "INR", "excluded"),
        (0, "month", "INR", "excluded"),
        (30000, "once", "INR", "review"),
        (300000, "year", "INR", "review"),
        (30000, "month", "USD", "review"),
        (30000, None, "INR", "review"),
        (None, None, None, "review"),
    ],
)
def test_pay_contract(amount, unit, cc, bucket):
    row = job(compensation=dict(amount=amount, currency=cc, period=unit))
    item = rank([row], spec(), [], NOW)[bucket][0]
    assert item["assessment"]["pay"]
    assert item["readiness"] == "review_required"


@pytest.mark.parametrize(
    "mode,bucket", [("exclude", "excluded"), ("review", "review"), ("include", "matches")]
)
@pytest.mark.parametrize("kind", ["country", "year", "pay", "band", "mode"])
def test_unknown_policy(kind, mode, bucket):
    change = dict(
        country={"countries": []},
        year={"graduates": []},
        pay={"compensation": None},
        band={"compensation": dict(min=21000, max=32000, currency="INR", period="month")},
        mode={"work_mode": None},
    )
    hit = rank([job(**change[kind])], spec(unknowns=mode, unknown_pay=mode), [], NOW)[bucket][0]
    assert any(e["state"] == "missing" for e in hit["assessment"]["evidence"])
    if mode == "include":
        assert hit["assessment"]["eligibility"] == "uncertain"


def test_alias_limits_and_history():
    from app.campaigns.prospects import normalized_company

    q = spec(locations=["Jaipur"], limit=1, required=["Python"], lookback=5)
    a = job(location="Pink City")
    assert rank([a], q, [], NOW, {})["matches"]
    assert rank([a], q, [], NOW, {normalized_company(a["company"]): NOW})["excluded"]
    assert rank([a], q, [], NOW)["review"]
    for mode in ["keyword", "bm25"]:
        jobs = [job(str(i)) for i in range(12)]
        search = spec(limit=3, retrieval=mode)
        ids = [
            j["canonicalId"]
            for offset in range(0, 12, 3)
            for j in rank(jobs[::-1], search, [], NOW, offset=offset)["matches"]
        ]
        assert ids == sorted(set(ids)) and len(ids) == 12


@pytest.mark.parametrize(
    "fields",
    [
        dict(title="Backend Internship – US-only"),
        dict(work_authorization=False),
        dict(countries=["US"]),
        dict(graduates=[2027]),
        dict(work_mode="onsite"),
        dict(location="Bengaluru"),
        dict(deadline="2026-12-01"),
        dict(closed=True),
        dict(stipend="unpaid"),
    ],
)
def test_no_score_escape(fields):
    q = spec(
        limit=1,
        locations=["Jaipur"],
        preferred=["Python"],
        unknowns="include",
        unknown_pay="include",
    )
    bad = job("bad", **fields)
    ok = job("ok", description="SQL")
    for method in ["keyword", "bm25"]:
        result = rank([bad, ok], q.model_copy(update={"retrieval": method}), [], NOW)
        assert [i["key"] for i in result["matches"]] == [legacy_key(ok)]
        assert result["excluded"][0]["weights"]["retrieval"] == 0


@pytest.mark.integration
def test_profile_precedence_feedback_and_comparison(connected):
    from app.workbench.samples import catalogue, seed

    data = catalogue()
    connected.app.state.catalog = data
    profile = seed(connected)
    first = post(
        connected,
        "ranking",
        spec=spec().model_dump(),
        details=True,
        profileVersion=profile["version"],
    )
    assert first["info"]["totals"] == {"matches": 4, "review": 7, "excluded": 8}
    matches = first["groups"]["matches"]
    assert {m["company"] for m in matches} == {
        "Example monthly",
        "Example threshold",
        "Example official",
    }
    assert matches[0]["unconfirmed"] == ["Redis"]
    assert matches[0]["matched"] == ["Python", "SQL"]
    assert matches[0]["projects"]
    assert any(m["assessment"]["applicationReadiness"] == "unverified_lead" for m in matches)
    assert [m["key"] for m in matches] == ask(connected, PROMPT)["roleKeys"]
    assert ask(connected, "Compare the first two")["roleKeys"] == [m["key"] for m in matches]
    connected.app.state.catalog = data[::-1]
    cv = ask(connected, "Prepare a CV for the second")
    assert cv["context"]["key"] == matches[1]["key"]
    assert "CV preview" in cv["text"]
    assert not post(connected, "ranking", spec={"graduate": 2027})["matches"]
    uid = matches[0]["key"]
    for option in ("relevant", "wrong location", "duplicate", "no longer interested", "clear"):
        current = connected.get(ROOT).json()
        connected.put(
            ROOT + "/feedback", json=dict(version=current["version"], key=uid, answer=option)
        ).raise_for_status()
        saved = connected.get(ROOT + "/ranking").json()
        assert saved["feedback"].get(uid) == (None if option == "clear" else option)
    assert [m["key"] for m in post(connected, "ranking", spec=spec().model_dump())["matches"]] == [
        m["key"] for m in matches
    ]
    ask(connected, PROMPT)
    data[0]["description"] = "Changed"
    assert "changed" in ask(connected, "Compare the first two")["text"]
    ask(connected, PROMPT)
    connected.put(
        "/api/v2/preferences",
        json=dict(
            expected_version=profile["version"],
            preferences=dict(excluded_companies=["Example monthly"]),
        ),
    ).raise_for_status()
    assert "profile changed" in ask(connected, "Prepare a CV for the second")["text"]
    stale = dict(
        version=connected.get(ROOT).json()["version"], spec={}, profileVersion=profile["version"]
    )
    assert connected.post(ROOT + "/ranking", json=stale).status_code == 409


@pytest.mark.integration
def test_saved_restoration_and_unknown_changes(connected):
    connected.app.state.catalog = [job(), job("missing", compensation=None)]
    q = spec().model_dump()
    first = post(connected, "ranking", spec=q, save_as="India")
    assert len(first["review"]) == 1
    assert post(connected, "ranking", spec={}, saved_name="India") == first
    assert len(post(connected, "ranking", spec={**q, "unknown_pay": "include"})["matches"]) == 2
    assert len(connected.get(ROOT + "/ranking").json()["recent"]) == 2
    for name in ["India", ""]:
        connected.put(
            ROOT + "/ranking/forget",
            json=dict(name=name, version=connected.get(ROOT).json()["version"]),
        ).raise_for_status()
    state = connected.get(ROOT + "/ranking").json()
    assert not state["saved"] and not state["recent"]


def test_required_python_distinct_from_preference():
    a = job(description="Python and R", required_skills=["Python", "R"])
    b = job("r", description="R", required_skills=["R"])
    q = interpret("Find remote Python internships").spec
    assert len(rank([a, b], q, [], NOW)["matches"]) == 1
    assert len(rank([a, b], spec(preferred=["Python"]), [], NOW)["matches"]) == 2


def test_confirmed_windows_and_authorizations():
    from types import SimpleNamespace as NS

    from app.profiles.schemas import Preferences, Window

    window = Window(
        track="summer_2027", confirmed=True, max_hours_per_day=6, locations=["Pink City"]
    )
    view = NS(
        preferences=Preferences(geographic_restrictions=["India"]),
        windows=[window],
        onboarding=NS(origin="blank"),
    )
    facts = [NS(kind="work_permission", value="India")]
    good = job(
        hours_per_day=4,
        work_authorization_required="India",
        duration_months=3,
        start_date="2027-05-01",
        posted_at="2026-12-20",
    )
    q = spec(available_from="2027-04-01", after="2026-12-01", minimum_months=2)
    assert rank([good], q, facts, NOW, view=view)["matches"]
    for change in (
        dict(hours_per_day=7),
        dict(location="Delhi"),
        dict(remote_countries=["US"]),
        dict(work_authorization_required="USA"),
        dict(duration_months=1),
        dict(start_date="2027-03-01"),
        dict(posted_at="2026-11-30"),
    ):
        assert rank([{**good, **change}], q, facts, NOW, view=view)["excluded"]
    with pytest.raises(ValueError):
        spec(available_from="2027-04-01", available_until="2027-03-02")


@pytest.mark.integration
def test_stateless_matching_does_not_write(connected, monkeypatch):
    monkeypatch.delenv("CAREERPILOT_LOCAL_MINILM", raising=False)
    connected.app.state.catalog = [job(), job("veto", work_authorization=False)]
    v = connected.get(ROOT).json()["version"]
    packet = dict(version=v, remember=False, details=True, spec=spec(retrieval="rrf").model_dump())
    result = connected.post(ROOT + "/ranking", json=packet).json()
    assert result["info"]["method"] == "keyword"
    assert result["info"]["fallback"] == "local_model_disabled"
    assert result["info"]["totals"] == dict(matches=1, review=0, excluded=1)
    assert not connected.get(ROOT + "/ranking").json()["recent"]
    assert connected.get(ROOT).json()["version"] == v
    assert connected.post(ROOT + "/ranking", json={**packet, "version": v + 1}).status_code == 409
