"""Authorization checks using synthetic local sessions only."""

# ruff: noqa: F401,F811
import pytest
from app.workbench.accounts import Accounts, Principal
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

OPERATOR = Principal("operator", "operator", "operator")


@pytest.mark.integration
def test_wrong_workspace_cannot_read_or_write(connected):
    view = connected.get(ROOT).json()
    assert view["roles"]
    foreign = {"X-Workspace": "another"}
    read = connected.get(ROOT, headers=foreign)
    write = connected.put(
        ROOT + "/bookmark",
        headers=foreign,
        json={
            "key": view["roles"][0]["id"],
            "saved": True,
            "version": view["version"],
            "profileVersion": None,
        },
    )
    assert (read.status_code, write.status_code) == (403, 403)
    assert connected.get(ROOT).json()["saved"] == view["saved"]


@pytest.mark.integration
def test_live_membership_after_login(connected):
    token = connected.cookies["cp_local"]
    grants = {OPERATOR}
    access = Accounts(lambda session: OPERATOR if session == token else None, grants, enabled=True)
    connected.app.state.accounts = access
    assert connected.get(ROOT).status_code == 200
    grants.clear()
    responses = [
        connected.get(path)
        for path in (ROOT, "/api/product", "/api/product/assistant", "/api/v2/profile")
    ]
    assert [r.status_code for r in responses] == [401] * 4
    assert all("Lab 0" not in r.text for r in responses)


@pytest.mark.integration
def test_membership_revocation_between_reservation_and_worker(connected, monkeypatch):
    from app.repositories.planning import PlanningState
    from app.workbench import worker

    grants = {OPERATOR}
    token = connected.cookies["cp_local"]
    connected.app.state.accounts = Accounts(
        lambda t: OPERATOR if t == token else None, grants, True
    )
    real = worker.run

    def revoke(sessions, key, revision):
        grants.clear()
        return real(sessions, key, revision)

    monkeypatch.setattr(worker, "run", revoke)
    version = connected.get(ROOT).json()["version"]
    response = connected.post(ROOT + "/tasks/documents", json={"version": version})
    assert response.status_code == 401
    assert connected.post(ROOT + "/tasks/documents", json={"version": version}).status_code == 401
    with connected.app.state.sessions() as db:
        records = db.get(PlanningState, "operator").data["workbench"]["tasks"]
        (task,) = records.values()
        assert (task["attempts"], task["status"]) == (0, "queued")


@pytest.mark.integration
def test_revoked_during_mutation_rolls_back(connected, monkeypatch):
    from app.dashboard import aurora_data

    grants = {OPERATOR}
    connected.app.state.accounts = Accounts(lambda _: OPERATOR, grants, True)
    view = connected.get(ROOT).json()
    real = aurora_data.mutate

    def revoke(*args, **kwargs):
        result = real(*args, **kwargs)
        grants.clear()
        return result

    monkeypatch.setattr(aurora_data, "mutate", revoke)
    r = connected.put(
        ROOT + "/bookmark",
        json=dict(
            key=view["roles"][0]["id"], saved=True, version=view["version"], profileVersion=None
        ),
    )
    assert r.status_code == 401
    grants.add(OPERATOR)
    current = connected.get(ROOT).json()
    assert (current["saved"], current["version"]) == (view["saved"], view["version"])


def test_revocation_during_stream_and_queued_search():
    user = Principal("synthetic", "group")
    repo = Accounts(lambda _: user, {user}, enabled=True)
    for key in ("one", "two"):
        repo.store("local", "events", key, key)
    repo.store("local", "tasks", "queued", {"search": "a"})
    repo.store("local", "search", "a", "private")
    stream = repo.stream("local")
    assert next(stream) == "one"
    repo.memberships.clear()
    with pytest.raises(PermissionError):
        next(stream)
    with pytest.raises(PermissionError):
        repo.run("local", "queued")


@pytest.mark.parametrize(
    "user",
    [
        None,
        Principal("operator", "private"),
        Principal("another", "operator"),
        Principal("a", "b", "operator"),
        Principal(" ", "x"),
    ],
)
def test_missing_or_ambiguous_binding_rejected(user):
    from app.dashboard.ownership import namespace

    with pytest.raises(PermissionError):
        namespace(user)
