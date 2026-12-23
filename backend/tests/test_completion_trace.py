"""The private trace is a bounded projection of existing job records."""

# ruff: noqa: F401,F811
import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from app.workbench import diagnostics
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

NOW = datetime(2027, 1, 1, tzinfo=UTC)


def test_trace_projection_never_echoes_work():
    item = "secret@example.invalid"
    rows = [
        dict(
            queue="documents",
            status="failed",
            correlation="b" * 20,
            attempts=1,
            created=NOW.isoformat(),
            error=item,
            summary=item,
            id=item,
        )
        for _ in range(34)
    ]
    rows.append(dict(rows[-1], status=item, attempts=item, queue=item, correlation=item))
    rows.append(dict(rows[0], status="working", resumable=True))
    out = diagnostics.trace(rows, NOW)
    assert len(out["recent"]) == 20 and out["failedExports"] == 34
    assert out["stalled"] == 1 and item not in json.dumps(out)
    assert out["recent"][0]["status"] == "working" and out["recent"][1]["status"] == "other"
    assert all(
        set(row) == {"queue", "status", "ageSeconds", "attempts", "correlation"}
        for row in out["recent"]
    )


@pytest.mark.integration
def test_workspace_trace(connected, monkeypatch, caplog):
    c = connected
    monkeypatch.setenv("CAREERPILOT_LOCAL_JOBS", "local")
    path = ROOT + "/health/trace"
    with caplog.at_level(logging.INFO, logger="workbench"):
        r = c.get(path)
    assert r.status_code == 200
    data = r.json()
    assert data["transport"] == "local" and data["recent"] == []
    assert data["backup"] == "unknown" and data["monitoring"] == "unavailable"
    assert "no-store" in r.headers["cache-control"]
    assert "recent" not in caplog.text
    monkeypatch.setattr(
        diagnostics,
        "dependencies",
        lambda _: {"ready": False, "database": "failed", "migration": "unknown"},
    )
    assert c.get(path).status_code == 503
    c.cookies.clear()
    assert c.get(path).status_code == 401


def test_local_sink_uses_only_alert_codes(caplog):
    sentinel = "private@example.invalid"
    metrics = dict(
        broker="degraded", monitoring="stale", stalled=2, failed=0, held=1, notes=sentinel
    )
    with caplog.at_level(logging.WARNING, logger="workbench"):
        codes = diagnostics.alerts(metrics)
    assert set(codes) == {"broker", "monitoring", "stalled", "held"}
    assert json.loads(caplog.records[0].message)["alerts"] == codes
    assert sentinel not in caplog.text


def test_recent_by_creation_not_json_key_order():
    from datetime import timedelta

    records = [
        dict(status="done", created=(NOW - timedelta(seconds=i)).isoformat()) for i in range(60)
    ]
    assert [item["ageSeconds"] for item in diagnostics.trace(records, NOW)["recent"]] == list(
        range(20)
    )
