"""Review admission and cancellation through the authenticated desk."""

# ruff: noqa: F401,F811
from uuid import uuid4

import pytest
from app.workbench.samples import seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import ask
from test_r6_conversation import PREP, Q
from test_r7_review import PATH, fixtures, inspect

pytestmark = pytest.mark.integration


def proposal(c):
    c.app.state.catalog = fixtures()
    seed(c)
    ask(c, Q)
    source = ask(c, PREP)
    return dict(key=source["context"]["key"], turn=source["id"])


def keep(c, target):
    item = inspect(c, **target)
    return dict(
        **target,
        version=c.get(ROOT).json()["version"],
        binding=item["binding"],
        action="save",
        operation=str(uuid4()),
    )


def test_redisplayed_proposal_cannot_create_another_review(connected):
    c = connected
    target = proposal(c)
    saved = c.post(PATH, json=keep(c, target)).json()
    assert saved["revision"] == 1 and saved["turn"] == target["turn"]
    second = c.post(PATH, json=keep(c, target))
    assert second.status_code == 409
    assert c.get(PATH).json()["activeReviews"] == 1
    paused = inspect(c, action="pause", key=saved["key"], revision=1, operation=str(uuid4()))
    assert paused["permission"] == "none"
    assert paused["history"][-1]["action"] == "pause"
    assert paused["history"][-1]["binding"] == saved["binding"]
    assert c.post(PATH, json=keep(c, target)).status_code == 409
    assert c.get(ROOT).json()["counts"]["drafts"] == 0


def test_bounded_calendar_is_revocable_without_grant(connected):
    c = connected
    target = proposal(c)
    saved = c.post(PATH, json=keep(c, {**target, "calendar": "all_days"})).json()
    assert saved["scope"]["calendar"] == "all_days"
    assert saved["scope"]["followup"]["days"] == [4, 9]
    assert saved["scope"]["followup"]["maximum"] == 2
    assert saved["scope"]["followup"]["zone"] == "Asia/Kolkata"
    assert saved["scope"]["followup"]["window"] == ["09:00", "18:00"]
    assert saved["permission"] == "none"
    revoke = dict(action="withdraw", key=saved["key"], revision=1, operation=str(uuid4()))
    result = inspect(c, **revoke)
    assert result["status"] == "withdrawn" and "approvedUntil" not in result
    assert result["history"][-1]["scope"] == saved["scope"]
    assert c.get(PATH).json()["activeReviews"] == 0
    assert c.post(PATH, json={**keep(c, target), "action": "save"}).status_code == 409
