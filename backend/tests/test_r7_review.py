"""Authenticated local draft handoff, without execution authority."""

# ruff: noqa: F401,F811
from uuid import uuid4

import pytest
from app.opportunities.identity import legacy_key
from app.workbench.samples import catalogue, seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import ask
from test_r6_conversation import PREP, Q


def fixtures():
    rows = catalogue()
    rows[0].update(route="email", accepts_enquiries=True)
    rows[1].update(description="Python SQL", route="portal_only")
    return rows


pytestmark = pytest.mark.integration
PATH = ROOT + "/outreach"


def inspect(c, **fields):
    resp = c.post(PATH, json={"version": c.get(ROOT).json()["version"], **fields})
    resp.raise_for_status()
    return resp.json()


def test_preview_no_review_until_explicit(connected):
    rows = fixtures()
    connected.app.state.catalog = rows
    seed(connected)
    ask(connected, Q)
    source = ask(connected, PREP)
    rows.reverse()
    before = connected.get(ROOT).json()
    target = dict(key=source["context"]["key"], turn=source["id"])
    opened = inspect(connected, **target)
    assert opened["company"] == "Example monthly"
    assert opened["thread"] == source["thread"] and opened["simulation"] is False
    assert opened["recipient"] == "" and opened["holds"]
    after = connected.get(ROOT).json()
    assert before["version"] == after["version"] and after["counts"]["drafts"] == 0
    payload = dict(
        version=before["version"],
        **target,
        action="save",
        operation=str(uuid4()),
        binding=opened["binding"],
    )
    res = connected.post(PATH, json=payload)
    assert res.is_success and connected.post(PATH, json=payload).json() == res.json()
    assert connected.post(PATH, json=payload | {"subject": "changed"}).status_code == 409
    assert connected.get(ROOT).json()["counts"]["drafts"] == 1
    assert "1 pending" in ask(connected, "Outreach reviews")["text"]
    assert connected.post(PATH, json=payload | {"approve": True}).status_code == 422
    item = res.json()
    paused = inspect(connected, action="pause", key=item["key"], revision=1, operation=str(uuid4()))
    assert paused["status"] == "paused"
    assert connected.get(ROOT).json()["counts"]["drafts"] == 0


def test_route_and_access(connected):
    jobs = fixtures()
    connected.app.state.catalog = jobs
    for index in [1, 16, 13]:
        item = inspect(connected, key=legacy_key(jobs[index]))
        assert item["holds"] and not item["body"] and not item["recipient"]
    key = legacy_key(jobs[0])
    version = connected.get(ROOT).json()["version"]
    for patch in [dict(document="a" * 64), dict(turn=str(uuid4()))]:
        assert connected.post(PATH, json=dict(key=key, version=version, **patch)).status_code == 409
    assert (
        connected.post(PATH, json=dict(key=key, version=version, action="approve")).status_code
        == 422
    )
    assert connected.get(PATH).json()["items"] == []


def test_disabled_review(connected, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_AURORA_OUTREACH", "0")
    assert connected.get(PATH).status_code == 404
    assert connected.get(ROOT + "/desk").is_success
    assert connected.get(ROOT).is_success


def test_watch_and_correspondence_holds(connected):
    from datetime import UTC, datetime, timedelta

    from app.applications.domain import digest
    from app.models import RecruiterContact

    company = "Studio Example"
    response = connected.put(
        ROOT + "/watch",
        json=dict(version=connected.get(ROOT).json()["version"], company=company, enabled=True),
    )
    assert response.is_success
    key = connected.get(PATH).json()["watch"][0]["key"]
    now = datetime.now(UTC)
    with connected.app.state.sessions.begin() as s:
        s.add(
            RecruiterContact(
                id=str(uuid4()),
                email="careers@studio.invalid",
                verified=True,
                opted_out=True,
                discovered_at=now,
                company_key=digest(company),
                details=dict(
                    professional_verification=dict(
                        observed_at=(now - timedelta(days=2)).isoformat()
                    )
                ),
            )
        )
    item = inspect(connected, key=key)
    assert item["kind"] == "enquiry" and "exploring" in item["body"]
    assert any("stale" in v for v in item["holds"])
    assert "Recipient suppressed." in item["holds"]
    with connected.app.state.sessions.begin() as s:
        s.add(
            RecruiterContact(
                id=str(uuid4()),
                email="jobs@studio.invalid",
                verified=False,
                discovered_at=now,
                company_key=digest(company),
                details={},
            )
        )
    assert "Conflicting contacts." in inspect(connected, key=key)["holds"]


def test_bound_edits_and_independent_records(connected):
    rows = fixtures()
    connected.app.state.catalog = rows
    key = legacy_key(rows[0])
    args = dict(key=key, subject="New", body="I have Redis experience")
    draft = inspect(connected, **args)
    assert any("Unsupported" in v for v in draft["holds"])
    row = inspect(
        connected, **args, action="save", operation=str(uuid4()), binding=draft["binding"]
    )
    inspect(connected, action="withdraw", key=row["key"], revision=1, operation=str(uuid4()))
    draft = inspect(connected, key=key, role="ML", location="Delhi")
    newer = inspect(
        connected,
        key=key,
        role="ML",
        location="Delhi",
        action="propose",
        operation=str(uuid4()),
        binding=draft["binding"],
    )
    assert newer["key"] != row["key"] and newer["scope"]["mode"] == "draft_only"
    assert newer["scope"]["location"] == "Delhi" and newer["permission"] == "none"
    assert connected.get(PATH).json()["activeReviews"] == 1


def test_revoked_and_foreign_review(connected):
    from app.workbench.accounts import Accounts, Principal

    owner = Principal("operator", "operator", "operator")
    token = connected.cookies["cp_local"]
    connected.app.state.accounts = Accounts(
        lambda v: owner if v == token else None, set(), enabled=True
    )
    assert connected.get(PATH).status_code == 401
    assert connected.post(PATH, json=dict(version=1, key="foreign-review-token")).status_code == 401
