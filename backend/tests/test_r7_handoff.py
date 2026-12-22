"""No promotion of standalone, planner or ordinary workspace permissions."""

# ruff: noqa: F401, F811
from uuid import uuid4

import pytest
from app.opportunities.identity import legacy_key
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r7_review import PATH, fixtures, inspect

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("action", ["approve", "simulate", "recover", "reconcile"])
def test_browser_cannot_install_transport(connected, monkeypatch, action):
    monkeypatch.setenv("CAREERPILOT_SIMULATION", "1")
    rows = fixtures()
    connected.app.state.catalog = rows
    draft = inspect(connected, key=legacy_key(rows[0]))
    row = inspect(
        connected,
        key=draft["roleKey"],
        action="save",
        binding=draft["binding"],
        operation=str(uuid4()),
    )
    request = dict(
        version=connected.get(ROOT).json()["version"],
        action=action,
        key=row["key"],
        revision=1,
        binding=row["binding"],
        operation=str(uuid4()),
    )
    endpoint = PATH + "/simulation"
    for bad in [
        dict(approved=True),
        dict(transport="recording"),
        dict(cc=["other@x.invalid"]),
        dict(sender="x@y.invalid"),
    ]:
        assert connected.post(endpoint, json=request | bad).status_code == 422
    assert connected.post(endpoint, json=request).status_code == 409
    connected.app.state.outreach_rehearsal = object()
    assert connected.post(endpoint, json=request).status_code == 409


@pytest.mark.parametrize(
    "extra",
    [
        {"subject": "a\nCc: alternate@a.invalid"},
        {"recipient": "a@b.invalid,x@y.invalid"},
        {"recipient": "1@a.invalid\rCc:2@b.invalid"},
        {"bcc": []},
        {"approved": True},
    ],
)
def test_invalid_envelope(connected, extra):
    assert (
        connected.post(PATH, json=dict(version=1, key="test-envelope") | extra).status_code == 422
    )
