"""Isolated Aurora integration checks. All records here are invented."""

# ruff: noqa: F401,F811
from datetime import UTC, datetime, timedelta

import pytest
from app.repositories.planning import state
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles


@pytest.mark.integration
def test_priority_windows_history_and_refresh(connected, profiles):
    now = datetime.now(UTC)
    with profiles.sessions.begin() as s:
        row = state(s)
        row.data = {
            **row.data,
            "deadlines": [
                dict(
                    id=str(i),
                    at=(now + timedelta(hours=i)).isoformat(),
                    kind="deadline",
                    title="Review",
                )
                for i in (-1, 1, 2, 80)
            ],
        }
    first = connected.get(ROOT).json()
    assert first["completion"] is None
    assert [p["title"] for p in first["priorities"]] == ["Review", "Review"]
    connected.post("/api/v2/profile", json={"timezone": "Asia/Kolkata"}).raise_for_status()
    view = connected.get(ROOT).json()
    assert view["timezone"] == "Asia/Kolkata" and view["completion"] is not None
    assert view["recent"][0]["group"] == "Profile"
    body = {
        "version": view["version"],
        "profileVersion": view["profileVersion"],
        "key": view["roles"][0]["id"],
        "saved": True,
    }
    connected.put(ROOT + "/bookmark", json=body).raise_for_status()
    assert connected.get(ROOT).json()["recent"][0]["group"] == "Saved"
