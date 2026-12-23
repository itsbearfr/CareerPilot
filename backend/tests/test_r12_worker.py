import pytest
from app.workbench import jobs, member_jobs


def test_disabled_no_fallback(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "process")
    monkeypatch.delenv("CAREERPILOT_STUDENT_LAB", raising=False)
    assert jobs.mode() == "disabled"
    assert not member_jobs.accepts({"authority": {}}, "a")
    monkeypatch.setenv("CAREERPILOT_STUDENT_LAB", "1")
    assert jobs.mode() == "process"
    with pytest.raises(PermissionError):
        member_jobs.bind({}, "a")
    assert jobs.consume(None, "a" * 64, 1, standalone=True) == "denied"


@pytest.mark.parametrize(
    "change",
    [
        dict(queue="executor"),
        dict(revision=True),
        dict(scope="operator"),
        dict(id="foreign"),
        dict(url="unexpected"),
    ],
)
def test_delivery_cannot_select_configuration(monkeypatch, change):
    from app.dashboard.ownership import namespace
    from app.workbench.accounts import Principal

    user = Principal("demo", "work")
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "process")
    monkeypatch.setenv("CAREERPILOT_STUDENT_LAB", "1")
    body = dict(scope=namespace(user), id="a" * 64, revision=1, queue="documents")
    with pytest.raises(PermissionError):
        member_jobs.resolve(None, user, {**body, **change})
