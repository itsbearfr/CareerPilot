import json
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.workbench.diagnostics import correlation, dependencies, event


def test_finite_diagnostics(caplog):
    sentinel = "private-test@example.invalid"
    with caplog.at_level(logging.INFO, logger="workbench"):
        key = "b" * 64
        assert event("request", key, "queued") == event("consumer", key, "done")
        assert event(sentinel, sentinel, sentinel) == "invalid"
    assert key not in caplog.text and sentinel not in caplog.text
    assert json.loads(caplog.records[0].message)["correlation"] == correlation(key)


def test_required_state():
    sessions = MagicMock()
    app = SimpleNamespace(sessions=None, state=SimpleNamespace(sessions=sessions))
    connection = sessions.return_value.__enter__.return_value
    connection.scalar.return_value = None
    assert dependencies(app)["migration"] == "missing"
    connection.scalar.return_value = True
    connection.scalars.return_value = ["0004"]
    assert not dependencies(app)["ready"]
    connection.scalars.return_value = ["0005"]
    assert dependencies(app)["ready"]
    connection.scalar.side_effect = RuntimeError("private-test@example.invalid")
    result = dependencies(app)
    assert not result["ready"] and "private-test" not in str(result)
