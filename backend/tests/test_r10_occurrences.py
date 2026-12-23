"""Calendar, contract and denial probes. See verify_occurrences for the HTTP race."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from app.workbench import occurrences as occ
from app.workbench.recipe import upcoming
from test_r10_builder import plan


def test_fold_and_gap():
    p = plan().model_copy(update=dict(zone="America/New_York", days=[6], hour=2, minute=30))
    times = upcoming(p, datetime.fromisoformat("2027-03-14T00:00:00Z"))
    assert times[0] == "2027-03-21T02:30:00-04:00"
    assert not occ.on_slot(p, datetime.fromisoformat("2027-03-14T07:30:00Z"))
    p = p.model_copy(update=dict(hour=1))
    assert occ.on_slot(p, datetime.fromisoformat("2027-11-07T05:30:00Z"))
    assert not occ.on_slot(p, datetime.fromisoformat("2027-11-07T06:30:00Z"))


def test_weekend_and_canonical():
    def parse(at):
        return occ.instant(occ.Event(uid="a" * 32, revision=1, at=at))

    a = parse("2027-01-08T08:00:00+05:30")
    assert a == parse("2027-01-08T02:30:00Z") and occ.on_slot(plan(), a)
    assert not occ.on_slot(plan(), parse("2027-01-09T02:30:00Z"))
    with pytest.raises(ValueError):
        parse("2027-01-08T08:00:00")


@pytest.mark.parametrize(
    "key", ["tenant", "owner", "session", "steps", "permission", "force", "filters"]
)
def test_minimal_contract(key):
    with pytest.raises(ValueError):
        occ.Event(uid="a" * 32, revision=1, at="2027-01-08T02:30:00Z", **{key: "override"})


def test_export_is_inactive():
    flow = json.loads(Path("workflows/n8n/automation.json").read_text("utf8"))
    assert flow["active"] is False and flow["settings"]["timezone"] == "Asia/Kolkata"
    schedule, node = flow["nodes"]
    assert schedule["parameters"]["rule"]["interval"][0]["expression"] == "0 0 8 * * 1-5"
    assert not node["retryOnFail"]
    assert node["parameters"]["genericAuthType"] == "httpHeaderAuth"
    assert "credentials" not in json.dumps(flow) and "://" not in json.dumps(flow)
    assert "timestamp" in node["parameters"]["jsonBody"]
