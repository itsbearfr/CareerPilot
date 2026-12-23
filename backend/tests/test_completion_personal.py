"""The dedicated local workspace cannot issue operator or test authority."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import make_url


@pytest.mark.parametrize(
    "bad",
    [
        "postgresql+psycopg://phase0_test@127.0.0.1:1234/careerpilot_test",
        "postgresql+psycopg://careerpilot_local@127.0.0.1:1234/careerpilot_applications",
        "postgresql+psycopg://careerpilot_local@localhost:1234/careerpilot_personal",
        "postgresql+psycopg://careerpilot_local@127.0.0.1:1234/careerpilot_personal?host=other.invalid",
        "postgresql+psycopg://other@127.0.0.1:1234/careerpilot_personal",
    ],
)
def test_personal_wrong_target_denied_before_sql(bad):
    from app.dashboard.personal import target

    with pytest.raises(PermissionError):
        target(SimpleNamespace(engine=SimpleNamespace(url=make_url(bad))))


def test_personal_must_match_identity_and_home(tmp_path):
    from app.dashboard import personal
    from app.dashboard.ownership import OPERATOR, namespace
    from app.workbench.accounts import Principal

    root = tmp_path.resolve()
    with pytest.raises(PermissionError):
        personal.identity(root)
    marker = root / ".personal"
    marker.write_text("operator")
    with pytest.raises(PermissionError):
        personal.identity(root)
    marker.write_text("b" * 32)
    user = personal.identity(root)
    assert user != OPERATOR and user.role == "member"
    assert namespace(user) != namespace(Principal("personal", "c" * 32))
    with pytest.raises(PermissionError):
        personal.identity(Path("relative"))
