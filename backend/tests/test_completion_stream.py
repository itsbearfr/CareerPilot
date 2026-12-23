"""Only reviewed reply text and the existing operation receipt may leave the stream."""

# ruff: noqa: F401,F811
import json
from uuid import uuid4

import pytest
from app.workbench.samples import catalogue, seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import THREAD
from test_r6_conversation import Q


def test_stream_revoked_before_receipt():
    from app.dashboard.aurora_assistant import frames

    checks = []

    def guard(owner):
        assert owner == "scope"
        if len(checks) == 1:
            raise PermissionError
        checks.append(1)

    parts = list(frames("A private reply. " * 500, {"id": "receipt"}, "scope", guard))
    assert len(parts) == 1 and set(json.loads(parts[0])) == {"delta"}
    assert "receipt" not in parts[0]
    text = "Hello ₹25,000.\n" + "界" * 14000
    events = [json.loads(line) for line in frames(text, {"id": "receipt"}, "scope", lambda _: None)]
    assert "".join(e["delta"] for e in events[:-1]) == text
    assert len(events) <= 17 and events[-1] == {"result": {"id": "receipt"}}


@pytest.mark.integration
def test_stream_and_json_share_operation(connected):
    c = connected
    c.app.state.catalog = catalogue()
    seed(c)
    endpoint = ROOT + "/assistant"
    view = c.get(ROOT).json()
    body = dict(
        version=view["version"],
        profileVersion=view["profileVersion"],
        thread=THREAD,
        text=Q,
        operation=str(uuid4()),
    )
    headers = {"accept": "application/x-ndjson"}
    result = c.post(endpoint, json=body, headers=headers)
    assert result.status_code == 200
    assert result.headers["content-type"].startswith(headers["accept"])
    assert "no-store" in result.headers["cache-control"]
    parsed = [json.loads(x) for x in result.text.splitlines()]
    assert len(parsed) >= 2
    turn = c.get(endpoint).json()["turns"][-1]
    assert "".join(x["delta"] for x in parsed[:-1]) == turn["text"]
    assert all(set(x) == {"delta"} for x in parsed[:-1])
    receipt = parsed[-1]["result"]
    assert receipt["id"] == turn["id"] and not receipt["external_action"]
    assert c.post(endpoint, json=body).json() == receipt
    assert c.post(endpoint, json=body, headers=headers).text == result.text
    assert c.post(endpoint, json=dict(body, text="Other"), headers=headers).status_code == 409
    assert sum(t["id"] == turn["id"] for t in c.get(endpoint).json()["turns"]) == 1
    c.cookies.clear()
    assert c.post(endpoint, json=body, headers=headers).status_code == 401
