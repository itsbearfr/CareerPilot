import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.applications.budgets import Limits, bind, configure, reserve, settle, usage
from app.applications.domain import ApplicationError
from app.models import BudgetReservation, CampaignBudget
from pydantic import ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def test_proposed_defaults_do_not_authorize_actions():
    limits = Limits()
    assert (
        limits.discovery,
        limits.eligibility,
        limits.preparation,
        limits.submission,
        limits.outreach,
    ) == (None, 200, 50, 30, 10)
    assert not limits.live_authorized


@pytest.mark.parametrize(
    "bad",
    [
        {"submission": -1},
        {"outreach": True},
        {"live_authorized": True},
        {"mode": "live"},
        {"timezone": "invalid-zone"},
        {"discovery": 200},
    ],
)
def test_invalid_limits_fail_closed(bad):
    with pytest.raises(ValidationError):
        Limits(**bad)


@pytest.fixture
def db(monkeypatch, settings):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL absent")
    assert make_url(url).database == "careerpilot_test"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DISCOVERY_API_KEY", settings.discovery_api_key.get_secret_value())
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    with engine.begin() as c:
        c.execute(text("TRUNCATE budget_reservations, budget_bindings, campaign_budgets"))
    yield sessionmaker(engine)
    with engine.begin() as c:
        c.execute(text("TRUNCATE budget_reservations, budget_bindings, campaign_budgets"))
    engine.dispose()


def policy(db, **kwargs):
    key = "sandbox-" + uuid4().hex
    with db.begin() as s:
        configure(s, key, Limits(**kwargs))
    return key


@pytest.mark.integration
def test_shared_concurrent_reservations_never_exceed_cap(db):
    key = policy(db, submission=3)

    def attempt(i):
        try:
            with db.begin() as s:
                return reserve(
                    s, key, "submission", "sandbox:job" + str(i), "bear" if i % 2 else "careerpilot"
                ).id
        except ApplicationError as e:
            return str(e)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count("campaign_budget_exhausted") == 9
    with db() as s:
        rows = s.scalars(select(BudgetReservation).where(BudgetReservation.budget_id == key)).all()
        assert len(rows) == 3


@pytest.mark.integration
def test_idempotency_owner_conflict_and_rollback(db):
    key = policy(db, submission=1)
    with db.begin() as s:
        first = reserve(s, key, "submission", "sandbox:job", "bear").id
    with db.begin() as s:
        assert reserve(s, key, "submission", "sandbox:job", "bear").id == first
    with pytest.raises(ApplicationError, match="duplicate_owner"), db.begin() as s:
        reserve(s, key, "submission", "sandbox:job", "careerpilot")
    other = policy(db, submission=1)
    with pytest.raises(RuntimeError), db.begin() as s:
        reserve(s, other, "submission", "sandbox:rollback", "bear")
        raise RuntimeError("rollback")
    with db.begin() as s:
        reserve(s, other, "submission", "sandbox:after", "careerpilot")


@pytest.mark.integration
def test_uncertain_capacity_survives_midnight_requires_manual_evidence(db):
    key = policy(db, submission=1)
    now = datetime(2026, 12, 1, 18, 29, tzinfo=UTC)
    with db.begin() as s:
        r = reserve(s, key, "submission", "sandbox:job", "bear", now)
        rid = r.id
        settle(s, rid, "uncertain", None, now=now)
    later = now + timedelta(minutes=2)
    with pytest.raises(ApplicationError, match="budget_exhausted"), db.begin() as s:
        reserve(s, key, "submission", "sandbox:new", "careerpilot", later)
    with pytest.raises(ApplicationError, match="manual_budget"), db.begin() as s:
        settle(s, rid, "confirmed", "sandbox://receipt", now=later)
    with pytest.raises(ApplicationError, match="evidence"), db.begin() as s:
        settle(s, rid, "released", "", manual=True, now=later)
    with db.begin() as s:
        settle(s, rid, "confirmed", "sandbox://receipt", manual=True, now=later)
        assert usage(s, key, "submission", "2026-12-02") == 1


@pytest.mark.integration
def test_weekdays_and_kind_limits_and_budget_config_audit(db):
    key = policy(db, outreach=1, preparation=0)
    saturday = datetime(2026, 12, 5, 8, tzinfo=UTC)
    with pytest.raises(ApplicationError, match="weekday"), db.begin() as s:
        reserve(s, key, "outreach", "sandbox:weekend", "bear", saturday)
    monday = datetime(2026, 12, 7, 0, tzinfo=UTC)
    with db.begin() as s:
        reserve(s, key, "outreach", "sandbox:monday", "bear", monday)
    with pytest.raises(ApplicationError, match="exhausted"), db.begin() as s:
        reserve(s, key, "outreach", "sandbox:next", "careerpilot", monday)
    with pytest.raises(ApplicationError, match="exhausted"), db.begin() as s:
        reserve(s, key, "preparation", "sandbox:prepare", "careerpilot", monday)
    with db.begin() as s:
        updated = configure(s, key, Limits(outreach=2), expected_version=1)
        assert len(updated.history) == 2 and updated.history[0]["config"]["outreach"] == 1
        reserve(s, key, "outreach", "sandbox:next", "careerpilot", monday)
    with pytest.raises(ApplicationError, match="version_conflict"), db.begin() as s:
        configure(s, key, Limits(), expected_version=1)


@pytest.mark.integration
def test_application_claim_reserves_and_uncertain_result_retains_capacity(db):
    from app.applications.fixtures import scenario
    from app.applications.service import create_application
    from test_application_postgres import Run

    run = object.__new__(Run)
    run.db, run.now = db, datetime.now(UTC)
    run.data, run.preparation = scenario(run.now)
    run.data.candidate_ref = "sandbox-" + uuid4().hex
    run.data.campaign_ref = "sandbox-" + uuid4().hex
    run.preparation.bundle["candidate"]["candidate_ref"] = run.data.candidate_ref
    run.preparation.bundle["campaign"]["campaign_id"] = run.data.campaign_ref
    with db.begin() as s:
        run.state = create_application(s, run.data, str(uuid4()), run.now)
    key = policy(db, submission=1)
    with db.begin() as s:
        bind(s, run.data.campaign_ref, key)
    run.approve()
    run.claim()
    run.do("result", actor="bear", attempt_id=run.state["attempt_id"], outcome="uncertain")
    with db() as s:
        rows = s.scalars(select(BudgetReservation).where(BudgetReservation.budget_id == key)).all()
        assert {r.kind: r.status for r in rows} == {
            "eligibility": "confirmed",
            "preparation": "confirmed",
            "submission": "uncertain",
        }
    with pytest.raises(ApplicationError, match="exhausted"), db.begin() as s:
        reserve(s, key, "submission", "sandbox:another", "careerpilot")


@pytest.mark.integration
def test_budget_api_auth_config_and_isolation(db, settings):
    from app.main import create_app
    from fastapi.testclient import TestClient

    key = "sandbox-" + uuid4().hex
    client = TestClient(create_app(settings, db.kw["bind"]))
    path = "/integration-sandbox/budgets/" + key
    assert client.get(path).status_code == 401
    headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
    response = client.put(path, headers=headers, json={"limits": {}, "expected_version": 0})
    assert response.status_code == 200
    assert response.json()["config"]["live_authorized"] is False
    assert (
        client.put(path, headers=headers, json={"limits": {}, "expected_version": 0}).status_code
        == 409
    )
    assert client.get(path, headers=headers).json()["used"]["submission"] == 0
    with db() as s:
        assert s.get(CampaignBudget, key).version == 1


@pytest.mark.integration
@pytest.mark.parametrize(
    "kind,cap", [("eligibility", 200), ("preparation", 50), ("submission", 30), ("outreach", 10)]
)
def test_revised_defaults_shared_between_owners_reject_next_attempt(db, kind, cap):
    key = policy(db)
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    with db.begin() as s:
        for i in range(cap):
            reserve(
                s, key, kind, "sandbox:default-" + str(i), "bear" if i % 2 else "careerpilot", now
            )
    with pytest.raises(ApplicationError, match="budget_exhausted"), db.begin() as s:
        reserve(s, key, kind, "sandbox:one-too-many", "bear", now)


def test_budget_operations_reject_development_database():
    from types import SimpleNamespace

    from app.applications.budgets import isolated

    session = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(
            url=make_url("postgresql+psycopg://test@127.0.0.1/careerpilot")
        )
    )
    with pytest.raises(ApplicationError, match="isolated_budget"):
        isolated(session)
