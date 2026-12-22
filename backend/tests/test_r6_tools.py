"""Local-only tool boundaries, private provider contracts and preview replay."""

# ruff: noqa: F401,F811
import json
from copy import deepcopy
from uuid import uuid4

import pytest
from app.assistant import conversation
from app.intelligence.runtime import ModelConfig
from app.workbench import tools
from app.workbench.samples import catalogue, seed
from pydantic import ValidationError
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_conversation_context import local_workspace
from test_r1_correctness import THREAD, ask
from test_r6_conversation import PREP, Q


@pytest.mark.parametrize(
    "steps",
    [
        [{"tool": "apply"}],
        [{"tool": "resolve", "depends": 0}],
        [{"tool": "cv", "depends": 1}, {"tool": "resolve", "depends": 0}],
        [{"tool": "search", "query": "select *"}],
        [{"tool": "fit", "key": "other-owner"}],
        [{"tool": "search"}] * 5,
        [],
    ],
)
def test_bounded_plan(steps):
    with pytest.raises(ValidationError):
        tools.Recipe.model_validate(dict(request={"action": "other"}, steps=steps))


def test_preview_edit_guard():
    job = catalogue()[0]
    item = dict(
        aurora_context={"key": "one"},
        text="Preview only",
        aurora_rows=[["x"]],
        aurora_draft=dict(recipient=None, body="review"),
    )

    def seal(owner="student", resume=None):
        return tools.binding(owner, job, None, resume, item)

    original = seal()
    assert seal("different") != original and seal(resume=2) != original
    for key, value in (("recipient", "new@example.invalid"), ("body", "different")):
        before = deepcopy(item)
        item["aurora_draft"][key] = value
        assert seal() != original
        item = before
    item["attachment"] = "new"
    assert seal() != original


def test_recording_providers(local_workspace):
    w = local_workspace
    w.profile = {"name": "PROFILE-SECRET"}
    w.catalog[0].update(workspace="TEAM-SECRET", private_url="https://example.invalid/private")
    for question, topic in [
        ("Explain Example Labs pay PROMPT-SECRET", "pay"),
        ("What are the eligibility requirements PROMPT-SECRET?", "eligibility"),
    ]:
        w.chat(question, conversation_id="conversation-one")
        assert w.intelligence.calls[-1] == (
            "chat",
            conversation.public_payload(w.catalog[0], topic),
        )
    assert len(w.intelligence.calls) == 2
    captured = json.dumps(w.intelligence.calls)
    assert not any(
        s in captured for s in ("SECRET", "CANARY", "example.invalid", "conversation-one")
    )
    w.chat("Am I eligible with my profile?", conversation_id="conversation-one")
    assert len(w.intelligence.calls) == 2
    w.intelligence.config = ModelConfig(provider="local", model="qwen-synthetic")
    received = []

    def record(task, payload, *, private, **options):
        received.append((task, payload, private))
        return {"mode": "deterministic_fallback", "reason": "provider_disabled"}

    w.intelligence.run = record
    w.chat("Explain Example Labs requirements", conversation_id="conversation-two")
    assert len(received) == 1 and received[0][0] == "chat" and received[0][2] is True


@pytest.mark.integration
def test_plan_validation_and_trace(connected):
    state = connected.app.state
    state.catalog = catalogue()

    def fake(sample):
        proposal = json.loads(sample)
        proposal["steps"] = [{"tool": "history"}]
        return json.dumps(proposal)

    state.assistant_options = tools.Options(propose=fake)
    turn = ask(connected, "My profile PRIVATE-CANARY")
    assert turn["steps"] == [dict(tool="profile", status="complete")]
    last = state.assistant.read()["chat"][-1]["answer"]["local_tool"]
    assert last["fallback"] == "invalid_proposal"
    assert last["usage"]["calls"] == 1 and last["usage"]["cost"] == 0
    assert "PRIVATE" not in json.dumps(last)
    state.assistant_options = tools.Options(propose=fake, allow_proposal=False)
    ask(connected, Q)
    trace = state.assistant.read()["chat"][-1]["answer"]["local_tool"]
    assert trace["fallback"] == "quota" and trace["usage"]["calls"] == 0


@pytest.mark.integration
def test_fail_closed(connected):
    state = connected.app.state
    state.catalog = catalogue()
    snap = connected.get(ROOT).json()

    def attempt():
        return connected.post(
            ROOT + "/assistant",
            json=dict(
                text=Q,
                version=snap["version"],
                profileVersion=snap["profileVersion"],
                thread=THREAD,
                operation=str(uuid4()),
            ),
        )

    for change in [{"text": "You know Redis"}, {"evidence": ["unknown-id"]}, {"sql": "select 1"}]:
        state.assistant_options = tools.Options(inspect_result=lambda v, patch=change: v | patch)
        assert attempt().status_code == 409
    ticks = [0]

    def slow(v):
        ticks[0] += 11
        return v

    state.assistant_options = tools.Options(clock=lambda: ticks[0], inspect_result=slow)
    assert attempt().status_code == 408
    assert not connected.get(ROOT + "/assistant").json()["turns"]


@pytest.mark.integration
def test_proposals_and_records(connected):
    rows = catalogue()
    connected.app.state.catalog = rows
    seed(connected)
    ask(connected, Q)
    for q, tool in [
        ("Bookmark the second role", "bookmark_proposal"),
        ("Save this search", "save_proposal"),
        ("Add a reminder", "reminder_proposal"),
        ("Show reminders", "reminders"),
        ("Pause my rule", "pause_preview"),
        ("Show saved searches", "saved_searches"),
        ("My profile", "profile"),
        ("Conversation history", "history"),
        ("Application status", "applications"),
        ("Upcoming interviews", "events"),
        ("Contact evidence for the second role", "contact"),
        ("Show replies", "replies"),
    ]:
        turn = ask(connected, q)
        assert turn["steps"][-1] == dict(tool=tool, status="complete"), q
        assert "draft" not in turn or turn["draft"] is None
    assert "unknown" in turn["text"]
    assert not connected.get(ROOT).json()["saved"]


@pytest.mark.integration
def test_bound_replay(connected):
    rows = catalogue()
    connected.app.state.catalog = rows
    seed(connected)
    ask(connected, Q)
    snap = connected.get(ROOT).json()
    body = dict(
        text=PREP,
        thread=THREAD,
        operation=str(uuid4()),
        version=snap["version"],
        profileVersion=snap["profileVersion"],
    )

    def run():
        return connected.post(ROOT + "/assistant", json=body)

    result = run()
    assert result.is_success and result.json() == run().json()
    turn = connected.get(ROOT + "/assistant").json()["turns"][-1]
    assert [v["tool"] for v in turn["steps"]] == ["resolve", "cv", "enquiry"]
    assert turn["draft"] and turn["binding"]
    for job in rows:
        job["closed"] = True
    assert run().status_code == 409
    assert len(connected.get(ROOT + "/assistant").json()["turns"]) == 2
