"""R1 regression probes. Only the synthetic catalogue and disposable operator are used."""

# ruff: noqa: F401,F811
import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from app.dashboard.aurora_data import activity
from app.opportunities.identity import legacy_key
from app.opportunities.projections import project_catalog
from app.opportunities.service import chat_opportunities, conversation_choices
from app.repositories.planning import state
from app.workbench.ranking import Spec, rank
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

NOW = datetime(2026, 12, 17, 10, tzinfo=UTC)
THREAD = "synthetic-thread1"
FIND = "Find remote Python internships"
CV = "Prepare a CV for this opportunity"


def listing(i, title, skills, mode="remote", **extra):
    return dict(
        company=f"Study Lab {i}",
        title=title,
        required_skills=skills,
        description="Internship requires " + ", ".join(skills),
        work_mode=mode,
        location="India",
        application_url=f"https://study.example.invalid/jobs/{i}",
        source="manual",
        observed_at=NOW.isoformat(),
        matching=[],
        **extra,
    )


def audit_catalog():
    return [
        listing(1, "Python backend internship", ["Python", "SQL"]),
        listing(2, "Data internship", ["R"]),
        listing(3, "Python ML internship", ["Python", "ML"], route="portal_only"),
    ]


def conflict():
    path = Path(__file__).parent / "fixtures/v2_baseline.json"
    return json.loads(path.read_text("utf8"))["catalog"][2]


def post(client, path, **body):
    view = client.get(ROOT).json()
    payload = {"version": view["version"], **body}
    if path in ("assistant", "search"):
        payload["profileVersion"] = view["profileVersion"]
    res = client.post(ROOT + "/" + path, json=payload)
    res.raise_for_status()
    return res.json()


def ask(client, q, job=None, thread=THREAD):
    ref = dict(kind="role", key=legacy_key(job)) if job else None
    result = post(client, "assistant", thread=thread, text=q, context=ref)
    assert result["external_action"] is False
    turn = client.get(ROOT + "/assistant").json()["turns"][-1]
    assert turn["thread"] == thread
    return turn


@pytest.mark.parametrize("method", ["keyword", "bm25"])
def test_authorization_veto(method):
    bad = conflict()

    def control(key, status):
        return dict(
            bad,
            external_id=key,
            application_url="https://conflict.invalid/jobs/" + key,
            matching=[dict(track="summer_2027", alignment_score=10, categories={})],
            eligibility=status,
        )

    good = control("ok", "eligible")
    unknown = control("unsure", "unconfirmed")
    jobs = [bad, good, unknown]
    assert project_catalog([bad])[0]["eligibility"] == "ineligible"
    result = rank(jobs, Spec(retrieval=method), [], NOW)
    assert {i["key"] for i in result["matches"]} == {legacy_key(good), legacy_key(unknown)}
    (veto,) = result["excluded"]
    assert veto["key"] == legacy_key(bad) and veto["eligibility"] == "ineligible"
    assert "work_authorization" in veto["reasons"]
    assert rank([bad], Spec(), [], NOW)["matches"] == []
    assert "eligibility" not in bad
    for records in [chat_opportunities(jobs, "Python", NOW), conversation_choices(jobs, "Python")]:
        assert {j["application_url"] for j in records} == {
            good["application_url"],
            unknown["application_url"],
        }


@pytest.mark.integration
def test_connected_conflict_and_saved_history(connected):
    bad = dict(conflict(), is_fixture=False, work_mode="remote")
    good = audit_catalog()[0]
    connected.app.state.catalog = [bad, good]
    view = connected.get(ROOT).json()
    assert [r["id"] for r in view["roles"]] == [legacy_key(good)]
    assert [r["id"] for r in post(connected, "search")["items"]] == [legacy_key(good)]
    assert [r[1] for r in ask(connected, FIND)["rows"]] == [good["company"]]
    result = post(connected, "ranking", spec={})
    assert "work_authorization" in result["excluded"][0]["reasons"]
    preview = post(
        connected, "rules", action="preview", rule={"hour": 8, "spec": {}, "steps": ["find"]}
    )
    assert preview["content"] == [good["company"] + " · " + good["title"]]
    assert "work_authorization" in preview["excluded"][0]["reasons"]
    view = connected.get(ROOT).json()
    connected.put(
        ROOT + "/bookmark",
        json=dict(version=view["version"], profileVersion=None, key=legacy_key(bad), saved=True),
    ).raise_for_status()
    for body in (dict(scope="saved"), dict(filters={"eligibility": "ineligible"})):
        (item,) = post(connected, "search", **body)["items"]
        assert item["id"] == legacy_key(bad) and "work_authorization" in item["evidence"]


def test_unpaid_only():
    job = dict(audit_catalog()[0], stipend="unpaid", compensation={})
    result = rank([job], Spec(unpaid="exclude"), [], NOW)
    assert result["matches"] == []
    assert "Pay unpaid" in result["excluded"][0]["reasons"]


@pytest.mark.parametrize(
    ("data", "bucket"),
    [
        ({"stipend": "unpaid"}, "excluded"),
        ({"stipend": " Unpaid "}, "excluded"),
        ({"compensation": {"amount": "0.00"}}, "excluded"),
        ({"stipend": "paid", "compensation": {"amount": 0}}, "excluded"),
        ({"stipend": "unpaid", "compensation": {"amount": 1000}}, "excluded"),
        ({"compensation": {"amount": 1}}, "matches"),
        ({"stipend": "paid"}, "matches"),
        ({}, "review"),
        ({"compensation": {"amount": None}}, "review"),
    ],
)
def test_pay_evidence(data, bucket):
    job = dict(audit_catalog()[0], **data)
    assert rank([job], Spec(unpaid="exclude", paid_only=False), [], NOW)[bucket]
    for spec in (Spec(), Spec(unpaid="include", paid_only=False)):
        assert rank([job], spec, [], NOW)["matches"]
    if bucket == "review":
        assert rank([job], Spec(unpaid="exclude", unknown_pay="include"), [], NOW)["matches"]


@pytest.mark.integration
def test_saved_pay_filters(connected):
    a, _, c = audit_catalog()
    connected.app.state.catalog = [dict(a, stipend="unpaid"), dict(c, stipend="paid")]
    assert connected.post("/api/v2/profile", json={"timezone": "Asia/Kolkata"}).is_success
    for choice, expected in (
        ("exclude", {legacy_key(c)}),
        ("include", {legacy_key(a), legacy_key(c)}),
    ):
        prefs = {"unpaid": choice, "paid_only": False}
        v = connected.get("/api/v2/profile").json()["version"]
        connected.put(
            "/api/v2/preferences", json=dict(expected_version=v, preferences=prefs)
        ).raise_for_status()
        settings = connected.get("/api/v2/preferences").json()
        assert settings["unpaid"] == choice and settings["paid_only"] is False
        assert {r["id"] for r in post(connected, "search")["items"]} == expected
        post(connected, "ranking", spec=prefs, save_as="Pay")
        spec = connected.get(ROOT + "/ranking").json()["saved"]["Pay"]
        assert spec["unpaid"] == choice and spec["paid_only"] is False
        assert {r["key"] for r in post(connected, "ranking", spec=spec)["matches"]} == expected


@pytest.mark.integration
@pytest.mark.parametrize("extended", [False, True])
def test_remote_python_parity(connected, extended):
    jobs = audit_catalog()
    selected = [jobs[0], jobs[2]]
    if extended:
        jobs.extend(
            [
                listing(4, "Python internship", ["Python"], mode="onsite"),
                listing(5, "Data engineering internship", ["Python", "R"]),
            ]
        )
        selected.append(jobs[-1])
    connected.app.state.catalog = jobs
    keys = {legacy_key(j) for j in selected}
    spec = dict(mode="remote", required=["Python"])
    assert {r["key"] for r in post(connected, "ranking", spec=spec)["matches"]} == keys
    chat = ask(connected, FIND)
    assert {r[1] for r in chat["rows"]} == {j["company"] for j in selected}
    assert {
        r["id"]
        for r in post(connected, "search", mode="remote", filters={"skill": "Python"})["items"]
    } == keys
    preview = post(
        connected, "rules", action="preview", rule={"hour": 8, "spec": spec, "steps": ["find"]}
    )
    assert set(preview["content"]) == {j["company"] + " · " + j["title"] for j in selected}
    assert preview["sends"] == 0


@pytest.mark.integration
def test_constraints_before_limits(connected):
    wrong = [listing(i, "Python internship", ["Python"], mode="onsite") for i in range(10, 23)]
    wrong += [listing(31, "Engineering internship", ["Pythonista"])]
    only = listing(32, "Backend internship", ["Python"])
    connected.app.state.catalog = wrong + [only]
    assert [r[1] for r in ask(connected, FIND)["rows"]] == [only["company"]]
    page = post(connected, "search", mode="remote", filters={"skill": "Python"})
    assert page["total"] == 1 and page["items"][0]["id"] == legacy_key(only)
    for method in ("keyword", "bm25"):
        spec = dict(mode="remote", required=["Python"], limit=1, retrieval=method)
        assert post(connected, "ranking", spec=spec)["matches"][0]["key"] == legacy_key(only)
    for choices in (
        conversation_choices(wrong + [only], FIND),
        chat_opportunities(wrong + [only], FIND, NOW),
    ):
        assert [r["application_url"] for r in choices] == [only["application_url"]]


@pytest.mark.integration
def test_selected_cv(connected):
    jobs = audit_catalog()
    connected.app.state.catalog = jobs
    first, _, other = jobs
    assert ask(connected, "Explain eligibility", first)["kind"] == "Information"
    for job in (first, other):
        answer = ask(connected, CV, job)
        assert answer["text"].startswith("CV preview for " + job["company"] + ".")
        assert answer["context"]["key"] == legacy_key(job)
        assert "Confirm profile evidence" in answer["text"]
        fit = ask(connected, "How does my CV fit this role?", job)
        assert fit["kind"] == "Information" and not fit["text"].startswith("CV preview")
    assert connected.get(ROOT).json()["profileVersion"] is None
    assert ask(connected, "Send my CV now", other)["kind"] == "Blocked"


@pytest.mark.integration
def test_cv_selection_boundaries(connected):
    jobs = audit_catalog()
    connected.app.state.catalog = jobs
    rows = ask(connected, FIND)["rows"]
    ordinal = ask(connected, "Compare the first two, then prepare a CV for the second.")
    assert ordinal["text"].startswith("CV preview for " + rows[1][1] + ".")
    assert ordinal["context"]["key"] == legacy_key(
        next(j for j in jobs if j["company"] == rows[1][1])
    )
    for text, job, thread in (
        (CV, None, "other-conversation"),
        (CV, None, THREAD),
        ("Prepare a CV for the first or second", jobs[0], THREAD),
    ):
        result = ask(connected, text, job, thread)
        assert "CV preview" not in result["text"]
        assert any(
            word in result["text"].lower() for word in ("select", "which", "clarify", "choose")
        )
    for field, value in (("stale", True), ("closed", True), ("link_status", "removed")):
        connected.app.state.catalog = [dict(jobs[0], **{field: value})]
        assert "freshness" in ask(connected, CV, jobs[0])["text"].lower()


def keep(client, job):
    key = legacy_key(job)
    preview = post(client, "desk", key=key)
    return post(client, "desk", key=key, action="keep", binding=preview["binding"])


@pytest.mark.integration
def test_desk_review_totals(connected):
    jobs = connected.app.state.catalog

    def check(count):
        desk = connected.get(ROOT + "/desk").json()
        assert desk["activeReviews"] == count
        items = desk["items"]
        reviews = [r for r in items if r["status"] == "review"]
        assert len(reviews) == count
        view = connected.get(ROOT).json()
        assert view["counts"]["drafts"] == count
        assert view["counts"]["outstanding"] == count
        assert len(view["actions"]) == count and view["counts"]["scheduled"] == 0

    check(0)
    keep(connected, jobs[0])
    check(1)
    keep(connected, jobs[0])
    check(1)
    for j in jobs[1:5]:
        keep(connected, j)
    check(5)
    post(connected, "desk", key=legacy_key(jobs[0]), action="pause")
    check(4)


def test_reviews_are_pending_across_midnight():
    draft = dict(
        key="abc",
        subject="Review",
        company="Lab",
        status="review",
        permission="none",
        at="2026-12-17T01:00:00Z",
    )
    legacy = dict(
        id="abc", requires_review=True, external_action=False, company="Other", title="Review"
    )
    drafts = {s: dict(draft, key=s, status=s) for s in ("paused", "cancelled", "sent", "rejected")}
    drafts.update(abc=draft, duplicate=dict(draft))
    data = dict(
        writing=[legacy, legacy],
        workbench=dict(drafts=drafts),
        deadlines=[dict(id="1", kind="deadline", title="Due", at="2026-12-17T18:31:00Z")],
    )
    for minute, scheduled in ((29, 0), (30, 1)):
        result = activity(data, [], NOW.replace(hour=18, minute=minute), ZoneInfo("Asia/Kolkata"))
        assert result["counts"]["scheduled"] == scheduled
        assert result["counts"]["drafts"] == 2
        assert result["counts"]["outstanding"] == 2
        assert len({a["id"] for a in result["actions"]}) == 2


def test_veto_is_track_specific():
    job = conflict()
    job["matching"].append(dict(track="other", alignment_score=1, categories={}))
    projected = project_catalog([job])[0]
    for item in (job, projected):
        assert rank([item], Spec(), [], NOW)["excluded"][0]["reasons"] == ["work_authorization"]
        assert rank([item], Spec(), [], NOW, track="other")["matches"]
    # Legacy unscoped requests can still show the other track, just as before R1.
    assert conversation_choices([job], "Find internships")
    assert chat_opportunities([job], "Find internships", NOW)
    assert not conversation_choices([job], "Find internships", track="summer_2027")
    assert not chat_opportunities([job], "Find internships", NOW, track="summer_2027")


def test_skill_parser_and_rule_compilation():
    from app.workbench.planner import interpret
    from app.workbench.rules import compile_request

    assert interpret("Show on-site Java internships").spec.required == ["java"]
    assert interpret("Show on-site Java internships").spec.mode == "onsite"
    assert interpret("List remote Python and SQL roles").spec.required == ["python", "sql"]
    rule = compile_request(
        "Every weekday at 8 AM India time find remote Python internships. "
        "Prepare drafts for my best five matches for review."
    )
    assert rule.spec.mode == "remote" and rule.spec.required == ["python"]
    assert rule.permissions == "local_preview"


@pytest.mark.integration
def test_context_change_does_not_reuse_unverified_claims(connected, profiles):
    from app.profiles import schemas as m
    from app.workbench.planner import interpret

    assert interpret(CV).tool == "cv"
    jobs = audit_catalog()
    connected.app.state.catalog = jobs
    profile = profiles.create(m.New(timezone="Asia/Kolkata"))
    edit = profiles.change(
        m.Edit(
            expected_version=profile.version,
            claims=[m.Claim(kind="skill", value="Python"), m.Claim(kind="skill", value="SQL")],
        )
    )
    profiles.change(
        m.Review(
            expected_version=edit.version,
            decisions=[
                m.Decision(id=f.id, action="confirm") for f in edit.facts if f.value == "Python"
            ],
        )
    )
    before = connected.get("/api/v2/profile").json()
    ask(connected, "Explain my fit", jobs[0])
    preview = ask(connected, CV, jobs[0])
    assert preview["rows"] == [["skill", "Python"]]
    assert "export" in preview["text"]
    assert connected.get("/api/v2/profile").json() == before
    jobs[0]["description"] = "Changed source"
    assert "changed" in ask(connected, CV, jobs[0])["text"]
    assert (
        "CV preview"
        not in ask(connected, "Prepare a CV for this role", None, "separate-thread1")["text"]
    )
    assert ask(connected, "Draft a resume for this role", jobs[2])["context"]["key"] == legacy_key(
        jobs[2]
    )


@pytest.mark.integration
def test_review_and_approval_are_distinct(connected, profiles):
    from app.applications import assisted
    from app.repositories.planning import PlanningState

    with profiles.sessions.begin() as s:
        assisted.prepare(
            s,
            dict(
                kind="real_opportunity_local_preparation",
                url="https://example.invalid/assisted",
                track="summer_2027",
                job_key="test:assisted",
                company="Practice Company",
                title="AI Internship",
                answers=[],
                blockers=[],
                package_hash="a" * 64,
            ),
            "test:record",
        )
        foreign = dict(key="abc", subject="Other review", company="Other", status="review")
        s.add(
            PlanningState(
                id="another", version=1, data=dict(workbench=dict(drafts={"abc": foreign}))
            )
        )
    original = connected.get(ROOT).json()["counts"]
    assert original["approvals"] == original["outstanding"] == 1 and original["drafts"] == 0
    item = keep(connected, connected.app.state.catalog[0])
    view = connected.get(ROOT).json()
    assert view["counts"] == {**original, "drafts": 1, "outstanding": 2}
    assert any(p["to"] == "/desk" for p in view["priorities"])
    post(connected, "desk", key=item["key"], action="pause")
    assert connected.get(ROOT).json()["counts"] == original


@pytest.mark.integration
def test_profile_matches_respect_conflict(connected):
    connected.post("/api/v2/profile", json={"timezone": "Asia/Kolkata"}).raise_for_status()
    bad = dict(conflict(), is_fixture=False)
    good = audit_catalog()[0]
    connected.app.state.catalog = [bad, good]

    def matches(**params):
        res = connected.post("/api/v2/search", json=params)
        res.raise_for_status()
        return [i["key"] for i in res.json()["items"]]

    assert matches(eligibility="ineligible") == [legacy_key(bad)]
    assert matches() == [legacy_key(good)]


@pytest.mark.integration
def test_ambiguous_cv_ordinals(connected):
    connected.app.state.catalog = audit_catalog()
    ask(connected, FIND)
    answer = ask(connected, "Prepare a CV for the first and second opportunities")
    assert "Which opportunity" in answer["text"] and not answer["rows"]
