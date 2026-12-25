"""Real database reservations with recording adapters and untrusted failure messages."""

# ruff: noqa: F401,F811
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from app.intelligence.runtime import Intelligence, ModelConfig
from app.models import InferenceRecord
from app.workbench import tools
from app.workbench.samples import catalogue
from sqlalchemy import select
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import THREAD
from test_workspace_chat_actions import Model

pytestmark = pytest.mark.integration
MARKER = "TRACE-CANARY-90"
URL = "https://private.invalid/student"
PAYLOAD = {"sources": [{"id": "s", "text": "Python"}]}


def recording(db, model, **overrides):
    options = dict(
        provider="openai",
        model="local-recording",
        paid_authorized=True,
        daily_budget_microusd=50000,
        input_microusd_per_token=0.01,
        output_microusd_per_token=1,
    )
    return Intelligence(db, ModelConfig(**(options | overrides)), model)


def test_declared_output_ceiling_controls_reservation(db):
    model = Model()
    model.max_completion_tokens = 2500
    service = recording(db, model, daily_budget_microusd=2000)
    assert service.run("chat", PAYLOAD).get("reason") == "model_budget_exhausted"
    assert not model.payloads


def test_fractional_usage_and_duplicate_providers(db):
    entered, release = Event(), Event()

    class Blocked(Model):
        last_usage = dict(prompt_tokens=11, completion_tokens=3)

        def assess(self, payload, schema):
            entered.set()
            assert release.wait(10)
            return super().assess(payload, schema)

    model = Blocked()
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(recording(db, model).run, "chat", PAYLOAD)
        try:
            assert entered.wait(10)
            second = recording(db, model).run("chat", PAYLOAD)
            assert second["reason"] == "prior_inference_unresolved_no_retry"
        finally:
            release.set()
        assert not first.result()["cached"]
    assert recording(db, model).run("chat", PAYLOAD)["cached"]
    with db() as s:
        (record,) = s.scalars(select(InferenceRecord)).all()
        assert record.status == "complete" and record.actual_microusd == 4
        assert record.input_tokens == 11 and record.output_tokens == 3
    assert len(model.payloads) == 1


@pytest.mark.parametrize(
    "failure", ["cancel", "invalid", "outage", "quota", "malformed", "timeout"]
)
def test_tool_failure_metadata_stays_private(connected, failure, caplog):
    state = connected.app.state
    state.catalog = catalogue()
    sample = []
    op = str(uuid4())
    now = [0]
    snap = connected.get(ROOT).json()
    request = dict(
        text="My profile " + MARKER + " " + URL,
        thread=THREAD,
        operation=op,
        version=snap["version"],
        profileVersion=snap["profileVersion"],
    )

    def model(value):
        sample.append(value)
        if failure == "outage":
            raise OSError(MARKER + URL)
        if failure == "timeout":
            now[0] = 3
        if failure == "cancel":
            r = connected.post(ROOT + "/assistant/cancel", json={"operation": op})
            assert r.json()["active"]
        return MARKER + URL if failure == "malformed" else value

    state.assistant_options = tools.Options(
        propose=model,
        allow_proposal=failure != "quota",
        clock=lambda: now[0],
        inspect_result=(lambda v: v | {"text": MARKER + URL}) if failure == "invalid" else None,
    )
    with caplog.at_level(logging.INFO, logger="app.workbench.tools"):
        result = connected.post(
            ROOT + "/assistant", json=request, headers={"accept": "application/x-ndjson"}
        )
    assert len(sample) == int(failure != "quota")
    trace = {}
    if failure in {"cancel", "invalid"}:
        assert result.status_code == 409
        assert not connected.get(ROOT + "/assistant").json()["turns"]
        assert any(r.name == "app.workbench.tools" for r in caplog.records)
    else:
        assert result.status_code == 200
        trace = state.assistant.read()["chat"][-1]["answer"]["local_tool"]
        assert (
            trace["fallback"]
            == {
                "quota": "quota",
                "outage": "provider_unavailable",
                "malformed": "invalid_proposal",
                "timeout": "proposal_timeout",
            }[failure]
        )
        assert trace["usage"]["cost"] == 0 and trace["usage"]["calls"] == len(sample)
    observed = json.dumps(
        [sample, trace, [r.message for r in caplog.records if r.name == "app.workbench.tools"]]
    )
    for forbidden in (MARKER, URL, op, THREAD):
        assert forbidden not in observed


@pytest.mark.parametrize("ceiling", [None, 0, -1, True, "1500"])
def test_invalid_provider_ceiling_cannot_call(db, ceiling):
    model = Model()
    model.max_completion_tokens = ceiling
    assert recording(db, model).run("chat", PAYLOAD)["reason"] == "invalid_output_limit"
    assert not model.payloads


def test_last_budget_slot_includes_unresolved_calls(db):
    class Hang(Model):
        def assess(self, payload, schema):
            self.payloads.append(payload)
            raise TimeoutError(MARKER)

    model = Hang()

    def attempt(i):
        return recording(db, model, daily_budget_microusd=2000).run(
            "chat", dict(PAYLOAD, question=str(i))
        )

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(attempt, [1, 2]))
    assert len(model.payloads) == 1
    assert sorted(v["reason"] for v in outcomes) == [
        "inference_failed_or_ungrounded",
        "model_budget_exhausted",
    ]
    with db() as s:
        (row,) = s.scalars(select(InferenceRecord)).all()
        assert row.status == "uncertain" and row.actual_microusd is None
        assert row.reserved_microusd > 1500 and MARKER not in str(row.output)
