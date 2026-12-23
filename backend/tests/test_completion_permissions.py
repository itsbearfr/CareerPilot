"""Only an owner's current membership can initiate queue mutations."""

from types import SimpleNamespace

import pytest
from app.dashboard import ownership, student
from app.workbench import occurrences
from app.workbench.accounts import Principal


@pytest.fixture()
def roles(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_STUDENT_LAB", "1")
    directory = student.Directory({}, student.FixtureIssuer(lambda: 1))
    keys = {
        role: directory.rotate("", student.Login("test", 100, "scope", 1, role))
        for role in ("member", "owner")
    }
    return directory, keys


@pytest.mark.parametrize(
    "path",
    [
        "tasks/discovery",
        "tasks/documents",
        "tasks/notifications",
        "jobs/discovery",
        "outreach",
        "automations/simulate",
    ],
)
def test_mutation_permits(roles, path):
    directory, keys = roles
    url = "/api/v2/aurora/" + path
    assert not directory.permits(keys["member"], url, "POST")
    assert directory.permits(keys["owner"], url, "POST")
    assert directory.permits(keys["member"], "/api/v2/aurora/tasks", "GET")
    assert directory.permits(keys["member"], "/api/v2/aurora/bookmark", "PUT")


def test_machine_rechecks_privilege_before_occurrence_lookup(roles, monkeypatch):
    directory, keys = roles
    principal = Principal("synthetic", "study")
    member = ownership.Grant(directory, keys["member"], principal)
    monkeypatch.setattr(directory, "lookup", lambda _: principal)
    monkeypatch.setattr(ownership.Grant, "verify", lambda _: ownership.namespace(principal))
    app = SimpleNamespace(state=SimpleNamespace(accounts=directory, principal=principal))
    monkeypatch.setattr(
        occurrences, "instant", lambda _: pytest.fail("read occurrence as an ordinary member")
    )
    with pytest.raises(PermissionError), occurrences.member(app, member):
        occurrences.admit(app, object())
