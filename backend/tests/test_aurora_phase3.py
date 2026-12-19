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


@pytest.mark.integration
def test_discovery_filters_and_private_searches(connected):
    http = connected
    base = dict(version=1, profileVersion=None)
    url = ROOT + "/search"
    assert http.post(url, json={**base, "filters": {"company": "Lab 3"}}).json()["total"] == 1
    assert http.post(url, json={**base, "filters": {"minimum": 1}}).json()["total"] == 0
    assert http.post(url, json={**base, "filters": {"bad": True}}).status_code == 422
    assert (
        http.post(url, json={**base, "filters": {"sort": "company"}}).json()["items"][2]["company"]
        == "Lab 10"
    )
    assert http.post(ROOT + "/companies", json={**base, "text": "Lab 3"}).json()["total"] == 1
    url = ROOT + "/searches"
    command = dict(**base, name="North", criteria={"filters": {"company": "Lab"}})
    r = http.put(url, json=command)
    r.raise_for_status()
    assert http.put(url, json=command).status_code == 409
    saved = http.get(ROOT).json()["searches"][0]
    assert saved["criteria"]["filters"]["company"] == "Lab"
    assert http.put(
        url, json={**command, "version": 2, "id": saved["id"], "name": "South"}
    ).is_success
    assert http.put(url, json={**base, "version": 3, "id": saved["id"], "delete": True}).is_success
    assert not http.get(ROOT).json()["searches"]


@pytest.mark.integration
def test_catalogue_duplicates_missing_and_expired(connected):
    jobs = connected.app.state.catalog
    assert (
        connected.post(
            ROOT + "/search",
            json={"version": 1, "profileVersion": None, "filters": {"employer": "Lab 1"}},
        ).json()["total"]
        == 1
    )
    jobs.append(dict(jobs[0]))
    jobs[0].pop("stipend", None)
    jobs[0].update(deadline="2021-02-01T10:00:00Z", work_mode="on-site")
    jobs[1].update(closed=True)
    assert connected.get(ROOT).json()["total"] == 11
    result = connected.post(
        ROOT + "/search", json={"version": 1, "profileVersion": None, "mode": "onsite"}
    ).json()
    assert result["total"] == 1 and result["items"][0]["availability"] == "Expired"
    assert result["items"][0]["compensation"] == ""
    assert connected.get(ROOT).json()["roles"][1]["availability"] == "Closed"


@pytest.mark.integration
def test_assisted_moves_need_receipt_and_exact_version(connected, profiles):
    from app.applications import assisted
    from test_product_completion import PACKAGE

    with profiles.sessions.begin() as s:
        record = assisted.prepare(
            s, dict(PACKAGE, kind="real_opportunity_local_preparation"), "example:1"
        )
    key = record["application_id"]
    body = dict(id=key, version=1, target="interview", note="Test timeline", confirm=True)
    url = ROOT + "/stage"
    assert connected.post(url, json=body).status_code == 409
    assert connected.post(url, json={**body, "target": "submitted"}).status_code == 422
    with profiles.sessions.begin() as s:
        assisted.record(
            s,
            key,
            1,
            "example:2",
            "submitted",
            "https://fixture.invalid/receipt",
            "test only",
            receipt_confirmed=True,
        )
    body["version"] = 2
    assert connected.post(url, json={**body, "confirm": False}).status_code == 422
    assert connected.post(url, json=body).is_success
    assert connected.post(url, json=body).status_code == 409
    assert (
        connected.post(url, json={**body, "version": 3, "target": "assessment"}).status_code == 409
    )
    data = connected.get(ROOT)
    assert "fixture.invalid/receipt" not in data.text and "Test timeline" not in data.text
    row = data.json()["applications"][0]
    assert row["status"] == "interview" and row["submittedAt"]
    assert [e["to"] for e in row["history"]] == ["prepared", "submitted", "interview"]
    assert sorted(row["targets"]) == ["offer", "rejected"]


@pytest.mark.integration
def test_aurora_manual_event_deduplication(connected):
    payload = dict(
        kind="assessment", title="Example", at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()
    )
    for version in (1, 2):
        assert connected.post(
            "/api/workflows",
            json=dict(action="deadline", expected_version=version, payload=payload),
        ).is_success
    assert len(connected.get(ROOT).json()["events"]) == 1


@pytest.mark.integration
def test_aurora_profile_roundtrip_and_limits(connected):
    url = "/api/v2/profile"
    v = connected.post(url, json={"mode": "blank", "timezone": "UTC"}).json()
    edit = connected.put(
        url,
        json={
            "expected_version": v["version"],
            "claims": [dict(kind="portfolio", value="https://fixture.invalid/")],
        },
    ).json()
    assert (
        connected.post(
            "/api/v2/onboarding",
            json=dict(expected_version=edit["version"], step="complete", confirm=True),
        ).status_code
        == 409
    )
    assert (
        connected.post(
            url + "/restore", json=dict(expected_version=v["version"], revision=1)
        ).status_code
        == 409
    )
    assert connected.get(ROOT).json()["planningStopped"] is True
    assert connected.get(ROOT).json()["activeResume"] is None


@pytest.mark.integration
def test_chat_history_and_draft_controls(connected, profiles):
    from app.assistant.conversation import history
    from app.repositories.planning import PlanningState

    http = connected
    url = ROOT + "/assistant"

    def ask(text, **updates):
        view = http.get(ROOT).json()
        return http.post(
            url,
            json={
                "version": view["version"],
                "profileVersion": None,
                "thread": "a" * 32,
                "text": text,
                **updates,
            },
        )

    key = http.get(ROOT).json()["roles"][0]["id"]
    ref = {"kind": "role", "key": key}
    assert ask("Draft enquiry", context=ref).is_success
    old = {
        "version": 1,
        "profileVersion": None,
        "thread": "a" * 32,
        "text": "Draft enquiry",
        "context": ref,
    }
    assert http.post(url, json=old).status_code == 409
    assert ask("send 1 email").is_success
    assert ask("Draft enquiry", context=None).is_success
    assert ask("Show eligibility", context={"kind": "role", "key": "missing"}).status_code == 409
    assert ask("Saved opportunities", thread="b" * 32).is_success
    with profiles.sessions() as s:
        data = s.get(PlanningState, "operator").data
    turns = history(data["assistant"], "a" * 32)
    assert len(turns) == 3 and not any(t["answer"]["external_action"] for t in turns)
    messages = http.get(url).json()["turns"]
    assert messages[0]["draft"]["recipient"] is None
    assert messages[1]["kind"] == "Blocked" and not messages[2]["draft"]
    assert "application_url" not in http.get(url).text
    assert data["planning_stopped"] is True
    assert ask("Review", action="rename").is_success
    assert ask("Delete", action="delete").is_success
    assert len(http.get(url).json()["turns"]) == 1


@pytest.mark.integration
def test_legacy_log_bounded_and_protected(connected, profiles):
    with profiles.sessions.begin() as s:
        row = state(s)
        legacy = {
            "question": "Old turn",
            "answer": {
                "text": "<script>example</script>",
                "outreach_action": {"status": "reconciliation_required"},
            },
        }
        row.data = {**row.data, "assistant": {"chat": [legacy] * 60}}
    url = ROOT + "/assistant"
    snapshot = connected.get(ROOT).json()
    payload = {
        "version": snapshot["version"],
        "profileVersion": None,
        "thread": "legacy",
        "text": "Delete",
        "action": "delete",
    }
    assert connected.post(url, json=payload).status_code == 409
    assert connected.post(
        url, json={**payload, "action": "ask", "text": "find internships"}
    ).is_success
    turns = connected.get(url).json()["turns"]
    assert len(turns) == 60 and turns[0]["kind"].startswith("Uncertain")
    assert turns[-1]["local"] and turns[-1]["kind"] == "Recommendation"
    assert not any(t["local"] for t in turns[:-1])
