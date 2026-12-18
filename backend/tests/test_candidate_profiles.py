"""Fictional records on the guarded disposable database only."""
# ruff: noqa: F401,F811

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier

import pytest
from app.applications.domain import digest
from app.dashboard.api import create_dashboard
from app.profiles import schemas as m
from app.profiles.database import ready, upgrade
from app.profiles.migration import Backfill
from app.profiles.search import compensation, evaluate
from app.profiles.store import Conflict, Profiles
from app.repositories.planning import PlanningState, state
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from test_application_postgres import db
from test_browser_worker import browser_db

ORIGIN = "http://127.0.0.1:8011"
TOKEN = "synthetic-local-profile-" + "x" * 36
KEY = "a" * 64
GRANT = {"package_hash": "b" * 64, "attachment_sha256": KEY, "evidence": {"held": True}}
LEGACY = {
    "candidate": {
        "full_name": {"value": "Alex Example", "status": "verified"},
        "skills": {"value": ["NLP", "Python"], "status": "verified"},
        "projects": [
            {
                "value": {
                    "title": "Language lab",
                    "technologies": ["Python"],
                    "metrics": ["12 examples"],
                    "supporting_evidence": "12 examples",
                },
                "status": "verified",
            }
        ],
    },
    "availability": {"summer_2027": {"start": {"value": "2027-05-01", "status": "verified"}}},
}
JOB = {
    "title": "Backend Engineering Intern",
    "application_url": "https://local.invalid/1",
    "company": "Example Lab",
    "work_mode": "remote",
    "location": "Remote",
    "stipend": "unknown",
    "description": "Python software",
    "matching": [],
}


@pytest.fixture
def profiles(browser_db):
    engine = browser_db.kw["bind"]
    upgrade(engine)
    ready(engine)
    with engine.begin() as c:
        c.execute(text("TRUNCATE candidate_local.workspaces CASCADE"))
        c.execute(text("TRUNCATE dashboard_local.planning_state"))
    return Profiles(browser_db)


def client(store, *, enabled=True, profile=None, **kwargs):
    app = create_dashboard(
        store.sessions.kw["bind"],
        TOKEN,
        profiles_enabled=enabled,
        profile=profile,
        catalog=[JOB],
        **kwargs,
    )
    http = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    assert http.post("/login", json={"token": TOKEN}).status_code == 200
    return http


def seed_legacy(store):
    with store.sessions.begin() as s:
        row = state(s)
        prefs = {
            "locations": "Remote, Example City",
            "target_roles": "Backend Development",
            "remote_start": "2027-01-01",
            "college_hours": "20",
            "future": {"v": 3},
        }
        row.data = {
            **row.data,
            "preferences": prefs,
            "preference_versions": [
                {"version": 1, "values": {"locations": "Other"}},
                {"version": 2, "values": prefs},
            ],
            "packages": [GRANT],
            "unrecognized": {"retain": True},
            "saved": ["old"],
            "assistant": {
                "base_id": KEY,
                "documents": {
                    KEY: {
                        "kind": "cv",
                        "sha256": KEY,
                        "id": KEY,
                        "version": 1,
                        "status": "approved_local_base",
                        "text": "Fictional CV",
                    }
                },
                "conversation_context": {"retain": True},
            },
        }
        return deepcopy(row.data)


def legacy(store):
    with store.sessions() as s:
        return s.get(PlanningState, "operator").data


@pytest.mark.integration
def test_empty_expansion_and_repeated_heads(profiles):
    engine = profiles.sessions.kw["bind"]
    upgrade(engine)
    with engine.connect() as c:
        assert c.scalar(text("SELECT version_num FROM public.alembic_version")) == "0005"
        assert (
            c.scalar(text("SELECT version_num FROM browser_local.alembic_version"))
            == "browser_0002"
        )
        assert (
            c.scalar(text("SELECT version_num FROM candidate_local.alembic_version"))
            == "candidate_0001"
        )
        assert not c.scalar(text("SELECT count(*) FROM dashboard_local.planning_state"))
    assert Backfill(profiles, {}).run(m.ImportRequest()).state == "empty"
    assert profiles.read() is None


@pytest.mark.integration
def test_auth_and_private_validation(profiles):
    with client(profiles) as http:
        path = "/api/v2/profile"
        assert http.get(path).json() is None
        assert http.patch(path, json={}).status_code == 405
        assert (
            http.post(path, headers={"Origin": "https://elsewhere.invalid"}, json={}).status_code
            == 403
        )
        assert http.get(path, headers={"Host": "localhost:8011"}).status_code == 403
        assert http.post(path, json={"owner": "FICTIONAL_PRIVATE"}).status_code == 422
        assert http.post(path, json={"timezone": "Invalid/Unknown"}).status_code == 422
        assert http.post(path, json={}).status_code == 200
        result = http.put(
            path,
            json={
                "expected_version": 1,
                "claims": [{"kind": "skill", "value": "FICTIONAL_PRIVATE", "status": "verified"}],
            },
        )
        assert result.status_code == 422 and "FICTIONAL_PRIVATE" not in result.text
        assert http.post(path, json={}).status_code == 409
        assert http.post(path, content=b"x" * 1048577).status_code == 413
        http.cookies.clear()
        assert http.get(path, headers={"x-campaign-key": TOKEN}).status_code == 401
    with pytest.raises(Conflict):
        Profiles(profiles.sessions, owner="another").read()


@pytest.mark.integration
def test_review_and_restore_keep_preferences_and_project_associations(profiles):
    v = profiles.create(m.New(timezone="Asia/Kolkata"))
    assert v.completeness.percent == 0
    v = profiles.change(
        m.Edit(
            expected_version=1,
            claims=[
                m.Claim(
                    kind="skill", value=" PYthon ", category="Language", proficiency="Intermediate"
                ),
                m.Claim(
                    kind="project",
                    value="Language lab",
                    project=m.Project(
                        technologies=["python"], github="https://github.com/example/example"
                    ),
                ),
                m.Claim(kind="achievement", value="Unsupported claim"),
            ],
        )
    )
    assert v.completeness.pending == 3 and not v.associations
    proposed = v.revision
    v = profiles.change(
        m.Review(
            expected_version=v.version,
            decisions=[
                m.Decision(id=f.id, action="reject" if f.kind == "achievement" else "confirm")
                for f in v.facts
            ],
        )
    )
    assert v.facts[0].normalized == "python" and v.facts[0].updated_at.tzinfo
    assert v.associations == {v.facts[1].id: [v.facts[0].id]}
    assert v.facts[2].status == "rejected" and v.completeness.percent == 20
    assert profiles.compare(proposed, v.revision).added == v.facts
    v = profiles.change(
        m.SetPreferences(
            expected_version=v.version, preferences=m.Preferences(cities=["Example City"])
        )
    )
    v = profiles.change(m.Restore(expected_version=v.version, revision=proposed))
    assert v.revision == 4 and v.completeness.pending == 3
    assert v.preferences.cities == ["Example City"] and v.preference_version == 2
    assert len(profiles.history()) == 4 and len(profiles.history(preferences=True)) == 2
    with pytest.raises(Conflict):
        profiles.change(m.Advance(expected_version=v.version, step="complete", confirm=True))


@pytest.mark.integration
def test_concurrent_writers_are_serialized(profiles):
    profiles.create(m.New())
    barrier = Barrier(2)

    def worker(name):
        barrier.wait(timeout=10)
        try:
            return profiles.change(
                m.Edit(expected_version=1, claims=[m.Claim(kind="skill", value=name)])
            ).version
        except Conflict as exc:
            assert str(exc) == "stale_profile_reload"
            return 0

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(worker, ["Python", "NLP"])) == [0, 2]
    assert len(profiles.read().facts) == 1


@pytest.mark.integration
def test_migration_interrupted_idempotent_preserves_legacy_and_approved_hashes(profiles):
    original = seed_legacy(profiles)
    before = digest(LEGACY)
    backfill = Backfill(profiles, LEGACY)
    dry = backfill.run(m.ImportRequest())
    assert dry.state == "ready" and profiles.read() is None
    request = m.ImportRequest(apply=True, source_sha256=dry.source_sha256)

    def crash():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        backfill.run(request, after_checkpoint=crash)
    assert profiles.read() is None and backfill.preview()[0].state == "pending"
    with pytest.raises(Conflict):
        profiles.create(m.New())
    result = backfill.run(request)
    assert result.integrity and result.counts == dict(
        facts=4, skills=2, projects=1, links=1, windows=2, preference_versions=2, resumes=1
    )
    assert backfill.run(request) == result and profiles.read().version == 1
    v = profiles.read()
    assert {w.track for w in v.windows} == {"summer_2027", "six_month_remote"}
    assert not any(w.confirmed for w in v.windows)
    assert v.resumes[0].sha256 == KEY and v.facts[-1].project.metrics == ["12 examples"]
    assert len(profiles.history()) == 1 and len(profiles.history(preferences=True)) == 2
    with client(profiles, profile=LEGACY) as http:
        assert len(http.get("/api/v2/profile/evidence").json()) == 4
        proposal = http.put(
            "/api/v2/profile",
            json={
                "expected_version": 1,
                "replaces": v.facts[0].id,
                "claims": [{"kind": "full_name", "value": "Alex Test"}],
            },
        ).json()
        assert proposal["facts"][0]["status"] == "verified"
        assert (
            http.post(
                "/api/v2/profile/review",
                json={
                    "expected_version": 2,
                    "decisions": [{"id": proposal["facts"][-1]["id"], "action": "confirm"}],
                },
            ).status_code
            == 200
        )
        assert len(http.get("/api/v2/profile/evidence").json()) == 3
        assert (
            http.put(
                "/api/v2/preferences",
                json={
                    "expected_version": 3,
                    "preferences": {
                        "cities": ["Another"],
                        "amount": "5000",
                        "currency": "INR",
                        "period": "month",
                    },
                },
            ).status_code
            == 200
        )
    assert backfill.run(request).integrity and profiles.read().version == 4
    with client(profiles, enabled=False, profile=LEGACY) as old:
        assert old.get("/api/v2/profile").status_code == 404
        product = old.get("/api/product").json()
        assert product["profile"] == LEGACY and product["packages"] == [GRANT]
    with client(profiles, profile=LEGACY) as fresh:
        assert fresh.get("/api/v2/profile").json()["version"] == 4
    assert legacy(profiles) == original and digest(LEGACY) == before


@pytest.mark.integration
def test_bad_source_and_intervening_write_never_overwrite(profiles):
    bad = Backfill(profiles, {"candidate": {"skills": {"value": "not a list"}}})
    assert bad.preview()[0].state == "invalid"
    partial = Backfill(profiles, {"candidate": {"degree": {"value": "BSc"}}})
    assert partial.preview()[1][0].facts[0].status == "proposed"
    dry = partial.preview()[0]
    request = m.ImportRequest(apply=True, source_sha256=dry.source_sha256)
    with profiles.sessions.begin() as s:
        row = state(s)
        row.data = {**row.data, "preferences": {"locations": "New"}}
    with pytest.raises(Conflict, match="repeat_dry_run"):
        partial.run(request)
    assert profiles.read() is None
    profiles.create(m.New())
    assert partial.preview()[0].state == "conflict"


@pytest.mark.integration
def test_dynamic_availability_search_and_reload(profiles):
    seed_legacy(profiles)
    with client(profiles) as http:
        assert http.post("/api/v2/profile", json={"mode": "blank"}).status_code == 200
        assert http.post("/api/v2/search", json={}).json()["items"][0]["pay"] == "unknown"
        windows = [
            {
                "track": t,
                "start": "2027-02-01",
                "end": "2027-03-10",
                "confirmed": True,
                "max_hours_per_day": 5,
                "max_hours_per_week": 25,
                "work_mode": "remote",
            }
            for t in (
                "summer_2027",
                "six_month_remote",
                "winter",
                "research",
                "semester",
                "part_time",
                "three_month",
                "six_month",
                "custom",
                "custom",
            )
        ]
        assert (
            http.put(
                "/api/v2/availability", json={"expected_version": 1, "windows": windows}
            ).status_code
            == 200
        )
        prefs = {
            "target_roles": ["Backend Development"],
            "required": ["roles"],
            "unknown_pay": "review",
        }
        assert (
            http.put(
                "/api/v2/preferences", json={"expected_version": 2, "preferences": prefs}
            ).status_code
            == 200
        )
        assert http.post("/api/v2/search", json={}).json()["total"] == 0
        assert http.post("/api/v2/search", json={"bucket": "review"}).json()["total"] == 1
        assert http.post("/api/v2/search", json={"expected_version": 1}).status_code == 409
        assert http.app.state.assistant.local_search([JOB]) == []
        assert http.get("/api/product").json()["packages"] == [GRANT]
    with client(profiles) as restarted:
        assert len(restarted.get("/api/v2/availability").json()) == 10
        assert restarted.get("/api/v2/preferences").json()["unknown_pay"] == "review"


@pytest.mark.parametrize("rule", ["include", "exclude", "review"])
def test_unknown_pay_and_periods(rule):
    p = m.Preferences(
        amount="500", currency="USD", period="month", unknown_pay=rule, paid_only=True
    )
    assert compensation(JOB, p) == (rule, "unknown")
    assert compensation({**JOB, "stipend": "unpaid"}, p) == ("exclude", "unpaid")
    for currency, period, amount, expected in [
        ("USD", "year", 10000, rule),
        ("INR", "month", 90000, rule),
        ("USD", "month", 499, "exclude"),
        ("USD", "month", 500, "include"),
    ]:
        assert (
            compensation(
                {**JOB, "compensation": dict(amount=amount, period=period, currency=currency)}, p
            )[0]
            == expected
        )
    assert evaluate(JOB, m.Preferences(geographic_restrictions=["India"]))[0] == "review"
    assert evaluate(JOB, m.Preferences(excluded_companies=["Example Lab"])) is None


@pytest.mark.parametrize(
    "model,data",
    [
        (m.Claim, {"kind": "project", "value": "Tool", "project": {"metrics": ["80%"]}}),
        (m.Claim, {"kind": "github", "value": "https://example.invalid"}),
        (m.Claim, {"kind": "portfolio", "value": "javascript:alert(1)"}),
        (m.Claim, {"kind": "skill", "value": "Python", "status": "verified"}),
        (m.Window, {"track": "custom", "start": "2028-01-01", "end": "2027-01-01"}),
        (m.Preferences, {"amount": 200}),
        (m.Preferences, {"target_roles": ["AI"], "excluded_roles": ["ai"]}),
        (m.Preferences, {"required": ["locations"]}),
    ],
)
def test_claim_and_preference_boundaries(model, data):
    with pytest.raises(ValidationError):
        model.model_validate(data)


@pytest.mark.integration
def test_replan_partial_import_and_reject_wrong_owner(profiles):
    with pytest.raises(Conflict, match="legacy_owner"):
        Backfill(Profiles(profiles.sessions, owner="other", workspace="other"), LEGACY)
    task = Backfill(profiles, LEGACY)
    dry = task.preview()[0]
    request = m.ImportRequest(apply=True, source_sha256=dry.source_sha256)

    def changed_source():
        with profiles.sessions.begin() as s:
            row = state(s)
            row.data = {**row.data, "preferences": {"locations": "New"}}

    with pytest.raises(Conflict, match="repeat_dry_run"):
        task.run(request, after_checkpoint=changed_source)
    assert profiles.read() is None
    with client(profiles, profile=LEGACY) as http:
        new = http.post("/api/v2/migration", json={}).json()
        assert new["state"] == "pending" and new["issues"] == ["legacy_source_changed"]
        assert len(http.get("/api/v2/legacy").json()["facts"]) == 4
        assert http.post(
            "/api/v2/migration", json={"apply": True, "source_sha256": new["source_sha256"]}
        ).json()["integrity"]
    assert profiles.read().preferences.cities == ["New"]


@pytest.mark.integration
def test_failed_copy_rolls_back_and_can_resume(profiles, monkeypatch):
    seed_legacy(profiles)
    task = Backfill(profiles, LEGACY)
    request = m.ImportRequest(apply=True, source_sha256=task.preview()[0].source_sha256)
    with monkeypatch.context() as patch:
        patch.setattr(task, "verify", lambda *args: False)
        with pytest.raises(Conflict, match="integrity_failure"):
            task.run(request)
    assert profiles.read() is None and task.preview()[0].state == "pending"
    assert task.run(request).integrity
    with profiles.sessions.begin() as s:
        s.execute(text("UPDATE candidate_local.candidate_facts SET value='changed'"))
    with pytest.raises(Conflict, match="profile_integrity"):
        profiles.read()


@pytest.mark.integration
def test_api_errors_do_not_include_database_exception(profiles, monkeypatch):
    with client(profiles) as http:

        def fail():
            raise RuntimeError("SYNTHETIC_PRIVATE_PATH")

        monkeypatch.setattr(http.app.state.profiles, "read", fail)
        r = http.get("/api/v2/profile")
        assert r.status_code == 500 and r.json() == {"detail": "profile_operation_failed"}


@pytest.mark.integration
def test_windows_and_fact_dates_are_normalized_to_utc(profiles):
    view = profiles.create(m.New(mode="demo"))
    assert view.onboarding.origin == "demo" and view.completeness.pending == 5
    assert all(f.updated_at.isoformat().endswith("+00:00") for f in view.facts)
    assert profiles.read() == view
    with pytest.raises(Conflict):
        profiles.change(
            m.Edit(
                expected_version=1,
                replaces="not-owned",
                claims=[m.Claim(kind="skill", value="Python")],
            )
        )
