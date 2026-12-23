import pytest
from app.dashboard import ownership
from app.workbench.accounts import Accounts, Principal


def test_no_disconnected_worker_inheritance():
    user = Principal("a", "study")
    accounts = Accounts({"s": user}.get, {user}, True)
    grant = ownership.Grant(accounts, "s", user)
    tag = ownership._current.set(grant)
    try:
        assert ownership.task_scope() == "host:" + ownership.namespace(user)
        accounts.memberships.remove(user)
        with pytest.raises(PermissionError):
            ownership.revalidate()
    finally:
        ownership._current.reset(tag)
    assert ownership.task_scope() == "operator"


def test_no_identity_selector(monkeypatch):
    from app.dashboard.student import Directory, FixtureIssuer

    monkeypatch.delenv("CAREERPILOT_STUDENT_LAB", raising=False)
    with pytest.raises(PermissionError):
        Directory({}, FixtureIssuer())
    monkeypatch.setenv("CAREERPILOT_STUDENT_LAB", "1")
    issuer = FixtureIssuer()
    assert issuer.consume("student@example.invalid") is None
    proof = issuer.issue("student")
    assert issuer.consume(proof) and not issuer.consume(proof)
    directory = Directory({}, issuer)
    with pytest.raises(PermissionError):
        directory.resolve("student")
