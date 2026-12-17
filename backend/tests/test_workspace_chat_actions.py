"""Fictional data/transports only; real PostgreSQL locks and durable command records."""
# ruff: noqa: F811

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
from app.applications.domain import ApplicationError
from app.assistant.intents import intent
from app.assistant.outreach_bridge import OutreachBridge, scoped_key
from app.campaigns import chat_outreach
from app.dashboard.api import create_dashboard
from app.dashboard.product import state
from app.intelligence.hosted import GroqProvider
from app.intelligence.runtime import Intelligence, ModelConfig
from app.matching.providers import ModelError
from fastapi.testclient import TestClient
from test_application_postgres import db  # noqa: F401
from test_assistant_workspace import workspace  # noqa: F401


@pytest.mark.parametrize(
    "question,kind",
    [
        ("Send 2 verified internship emails", "send"),
        ("please send mails", "send"),
        ("Do not send emails", "conversation"),
        ("Did you send emails?", "conversation"),
        ("Give me updates", "updates"),
        ("Which companies can I manually apply to?", "opportunities"),
        ("Which portals are open?", "opportunities"),
    ],
)
def test_intent_never_turns_a_question_or_negative_into_dispatch(question, kind):
    assert intent(question)["kind"] == kind


def test_opportunities_are_database_answers_without_a_model(workspace):
    response = workspace.chat("Which internships can I apply to manually?")
    assert response["mode"] == "catalog_query"
    assert response["opportunities"] == [] and response["external_action"] is False
    assert workspace.chat("give me updates")["mode"] == "authoritative_backend_query"


def test_explicit_send_defaults_to_one_and_is_idempotent(workspace):
    calls = []
    workspace.outreach_command = lambda **kw: (
        calls.append(kw)
        or {
            "status": "completed" if kw["execute"] else "preview",
            "sent": 1 if kw["execute"] else 0,
        }
    )
    assert workspace.chat("Send emails")["outreach_action"]["status"] == "held"
    key = "fictional-request-0001"
    assert workspace.chat("Send emails", operation_id=key)["outreach_action"]["sent"] == 1
    assert workspace.chat("Send emails", operation_id=key)["outreach_action"][
        "replayed_without_dispatch"
    ]
    assert len(calls) == 1 and calls[0]["execute"] and calls[0]["count"] == 1
    with pytest.raises(ValueError, match="identity_conflict"):
        workspace.chat("Send 2 emails", operation_id=key)


def test_ambiguous_failure_blocks_new_send_requests(workspace):
    calls = []
    workspace.outreach_command = lambda **kw: (
        calls.append(kw) or {"status": "reconciliation_required", "sent": None}
    )
    workspace.chat("Send 1 email", operation_id="fictional-request-0001")
    result = workspace.chat("Send 1 email", operation_id="fictional-request-0002")
    assert result["outreach_action"]["status"] == "reconciliation_required"
    assert len(calls) == 1
    assert (
        workspace.chat("Send 30 emails", operation_id="fictional-request-0003")["outreach_action"][
            "status"
        ]
        == "held"
    )


class Model:
    def __init__(self):
        self.payloads = []

    def assess(self, payload, schema):
        self.payloads.append(payload)
        return {
            "paragraphs": [
                {"text": "Python is mentioned.", "source_ids": [payload["sources"][0]["id"]]}
            ],
            "missing_evidence": [],
        }


def groq_config(**kwargs):
    return ModelConfig(
        provider="groq",
        model="fixture",
        free_hosted_authorized=True,
        zero_retention_confirmed=True,
        **kwargs,
    )


def test_private_cv_email_and_raw_question_do_not_reach_groq(workspace, db):
    model = Model()
    workspace.intelligence = Intelligence(db, groq_config(), model)
    workspace.catalog = [
        {
            "source": "lever",
            "board": "fictional",
            "external_id": "j1",
            "company": "Example",
            "title": "Python Intern",
            "application_url": "https://example.invalid/job",
            "description": "Python experience. " * 25,
            "is_fixture": False,
            "observed_at": datetime.now(UTC).isoformat(),
        }
    ]
    workspace.chat("My private CV contains SECRET-PHONE; explain my experience")
    assert model.payloads == []
    response = workspace.chat(
        "Explain this job and my SECRET-PHONE", context_id="https://example.invalid/job"
    )
    assert response["mode"] == "groq" and len(model.payloads) == 1
    assert "SECRET-PHONE" not in json.dumps(model.payloads)
    assert model.payloads[0]["sources"][0]["id"] == "public-job"


def test_free_groq_daily_limit_and_private_gate(db):
    model = Model()
    service = Intelligence(db, groq_config(requests_per_day=1), model)
    payload = {"sources": [{"id": "s", "text": "Python"}]}
    assert service.run("chat", payload, private=True)["reason"] == "private_content_stays_local"
    assert service.run("chat", payload)["mode"] == "groq"
    assert (
        service.run("chat", {**payload, "question": "different"})["reason"] == "hosted_daily_limit"
    )
    assert len(model.payloads) == 1


def test_typed_chat_is_separately_gated_audited_cached_and_bounded(db):
    class Advice:
        def __init__(self):
            self.payloads = []

        def assess(self, payload, schema):
            self.payloads.append(payload)
            return {
                "paragraphs": [
                    {"text": "Practice explaining your project tradeoffs.", "source_ids": []}
                ],
                "missing_evidence": [],
            }

    model = Advice()
    payload = {"question": "How can I prepare?", "sources": [], "conversation": []}
    off = Intelligence(db, groq_config(), model)
    assert off.run("career_chat", payload)["reason"] == "typed_chat_not_authorized"
    assert not model.payloads
    on = Intelligence(db, groq_config(typed_chat_authorized=True, requests_per_day=1), model)
    assert on.run("career_chat", payload, private=True)["reason"] == "private_content_stays_local"
    assert on.run("career_chat", payload)["mode"] == "groq"
    assert on.run("career_chat", payload)["cached"] is True
    assert (
        on.run("career_chat", {**payload, "question": "Different"})["reason"]
        == "hosted_daily_limit"
    )
    assert len(model.payloads) == 1


def test_chat_conversation_identifiers_survive_api_and_new_chat_is_isolated(workspace):
    workspace.chat("What happened today?", conversation_id="fictional-session-0001")
    assert workspace.read()["chat"][-1]["conversation_id"] == "fictional-session-0001"
    from app.assistant.api import Chat

    assert Chat(question="Hello", conversation_id="fictional-session-0002").conversation_id
    with pytest.raises(ValueError):
        Chat(question="Hello", conversation_id="../../bad")


@pytest.mark.parametrize(
    "code,reason",
    [
        (401, "hosted_key_invalid"),
        (429, "hosted_free_quota_reached"),
        (302, "hosted_request_failed"),
    ],
)
def test_hosted_failure_is_sanitized_and_not_retried(code, reason):
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.host == "api.groq.com"
        assert "tools" not in json.loads(request.content)
        return httpx.Response(
            code, json={"secret": "NEVER DISPLAY"}, headers={"Location": "https://example.invalid"}
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ModelError, match=reason):
            GroqProvider("fake-key", "fixture", client).assess({}, {})
    assert len(calls) == 1


def fake_plan(host, request):
    return {
        "status": "preview",
        "selection_hash": "a" * 64,
        "_items": [{"operation_id": "fixture-mail"}],
    }


def host_for(db):
    return SimpleNamespace(
        sessions=db,
        config={"monitoring_enabled": True},
        monitor=lambda: {"status": "complete", "coverage_gaps": 0},
        send_candidate=lambda item: {"status": "accepted"},
    )


def test_canonical_request_replay_changed_hash_and_monitoring_hold(workspace, db, monkeypatch):
    monkeypatch.setattr(chat_outreach, "plan", fake_plan)
    host = host_for(db)
    calls = []
    host.send_candidate = lambda item: calls.append(item) or {"status": "accepted"}
    request = chat_outreach.Request(operation_id="fictional-request-0001", selection_hash="a" * 64)
    assert chat_outreach.execute(host, request)["sent"] == 1
    assert chat_outreach.execute(host, request)["sent"] == 1
    assert len(calls) == 1
    with pytest.raises(ApplicationError, match="identity_conflict"):
        chat_outreach.execute(host, request.model_copy(update={"count": 2}))
    host.monitor = lambda: {"status": "partial", "coverage_gaps": 1}
    held = chat_outreach.execute(
        host, request.model_copy(update={"operation_id": "fictional-request-0002"})
    )
    assert held["status"] == "reconciliation_required" and len(calls) == 1


def test_worker_crash_preserves_dispatch_intent_without_retry(workspace, db, monkeypatch):
    monkeypatch.setattr(chat_outreach, "plan", fake_plan)
    host = host_for(db)

    def crash(_):
        raise KeyboardInterrupt("fictional process interruption")

    host.send_candidate = crash
    request = chat_outreach.Request(operation_id="fictional-request-0003", selection_hash="a" * 64)
    with pytest.raises(KeyboardInterrupt):
        chat_outreach.execute(host, request)
    assert chat_outreach.execute(host, request)["status"] == "reconciliation_required"
    with db() as s:
        assert (
            state(s).data["chat_outreach_requests"][request.operation_id]["status"] == "dispatching"
        )


def test_concurrent_chat_requests_share_hourly_lock(workspace, db, monkeypatch):
    monkeypatch.setattr(chat_outreach, "plan", fake_plan)
    host = host_for(db)
    entered, release = Event(), Event()

    def sending(_):
        entered.set()
        assert release.wait(8)
        return {"status": "accepted"}

    host.send_candidate = sending
    request = chat_outreach.Request(operation_id="fictional-concurrent-1", selection_hash="a" * 64)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(chat_outreach.execute, host, request)
        assert entered.wait(8)
        try:
            assert (
                chat_outreach.execute(
                    host, request.model_copy(update={"operation_id": "fictional-concurrent-2"})
                )["status"]
                == "busy"
            )
        finally:
            release.set()
        assert first.result()["sent"] == 1


def test_scoped_bridge_key_cannot_trigger_hourly_cycle(workspace, db, monkeypatch):
    monkeypatch.setattr(
        chat_outreach, "plan", lambda *args: {"status": "disabled", "candidates": []}
    )
    secret = "k" * 40
    app = create_dashboard(
        db.kw["bind"],
        "t" * 40,
        campaign_factory=lambda *a: host_for(db),
        campaign_trigger_key=secret,
    )
    client = TestClient(app, base_url="http://127.0.0.1:8011")
    headers = {"origin": "http://127.0.0.1:8011", "x-workspace-key": scoped_key(secret)}
    assert (
        client.post(
            "/api/workflows/outreach-preview", json={"count": 1}, headers=headers
        ).status_code
        == 200
    )
    assert (
        client.post("/api/workflows/autonomous-cycle", json={}, headers=headers).status_code == 401
    )
    assert (
        client.post(
            "/api/workflows/outreach-preview",
            json={"count": 1},
            headers={"origin": headers["origin"], "x-campaign-key": secret},
        ).status_code
        == 401
    )


def test_bridge_has_no_remote_destination_or_automatic_retry(tmp_path):
    path = tmp_path / "credential.json"
    path.write_text(json.dumps({"key": "k" * 40}))
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.host == "127.0.0.1" and request.url.port == 8015
        raise httpx.ReadTimeout("fictional timeout")

    bridge = OutreachBridge(
        path, lambda **kw: httpx.Client(transport=httpx.MockTransport(respond), **kw)
    )
    assert (
        bridge(count=1, target="", operation_id="fictional-request-1", execute=True)["status"]
        == "unavailable"
    )
    assert len(calls) == 1


def test_dispatch_server_error_is_uncertain_and_not_retried(tmp_path):
    path = tmp_path / "credential.json"
    path.write_text(json.dumps({"key": "k" * 40}))
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path.endswith("preview"):
            return httpx.Response(200, json={"candidates": [{}], "selection_hash": "a" * 64})
        return httpx.Response(500)

    bridge = OutreachBridge(
        path, lambda **kw: httpx.Client(transport=httpx.MockTransport(respond), **kw)
    )
    result = bridge(count=1, target="", operation_id="fictional-request-1", execute=True)
    assert result["status"] == "reconciliation_required" and result["sent"] is None
    assert len(calls) == 2


@pytest.mark.parametrize(
    "finish,reason",
    [("length", "hosted_output_truncated"), ("tool_calls", "hosted_output_rejected")],
)
def test_hosted_completion_guard_rejects_partial_or_action_output(finish, reason):
    calls = []

    def respond(request):
        body = json.loads(request.content)
        assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False
        assert body["max_completion_tokens"] == 2500 and "tools" not in body
        calls.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": finish, "message": {"content": "{}"}}],
                "usage": {"total_tokens": 10},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = GroqProvider("fictional-key", "openai/gpt-oss-20b", client)
        with pytest.raises(ModelError, match=reason):
            model.assess({"sources": [{"id": "public", "text": "Public job"}]}, {})
        assert model.last_usage["total_tokens"] == 10
    assert len(calls) == 1


def test_real_plan_respects_freshness_capacity_and_interrupted_request_holds(
    workspace, db, monkeypatch
):
    from contextlib import contextmanager

    @contextmanager
    def no_recorded_sends():
        yield SimpleNamespace(scalars=lambda *args: [])

    host = host_for(db)
    host.config["workspace_outreach_commands_enabled"] = True
    host.outreach_sessions = no_recorded_sends
    host.status = lambda: {"outreach_active": True, "remaining": 1}
    monkeypatch.setattr(
        chat_outreach,
        "authority",
        lambda *a: (SimpleNamespace(fingerprint=lambda: "fixture-grant"), None),
    )
    now = datetime(2026, 12, 16, 10, tzinfo=UTC)
    candidate = dict(
        operation_id="fixture-plan",
        source_observed_at=now.isoformat(),
        contact={"professional": True},
        package={
            "company_domain": "example.invalid",
            "recipient": "careers@example.invalid",
            "subject": "Fictional inquiry",
        },
    )
    with db.begin() as s:
        row = state(s)
        row.data = {**row.data, "outreach_candidates": [candidate]}
    request = chat_outreach.Preview(count=3)
    assert len(chat_outreach.plan(host, request, now)["candidates"]) == 1
    assert not chat_outreach.plan(
        host, request.model_copy(update={"target": "other.invalid"}), now
    )["candidates"]
    with db.begin() as s:
        row = state(s)
        row.data = {
            **row.data,
            "chat_outreach_requests": {
                "old": {"status": "dispatching", "selected_operations": ["fixture-plan"]}
            },
        }
    assert not chat_outreach.plan(host, request, now)["candidates"]
    host.config["workspace_outreach_commands_enabled"] = False
    assert chat_outreach.plan(host, request, now)["status"] == "disabled"


def test_explicit_send_twenty_uses_existing_command_without_changing_limit(workspace):
    calls = []
    workspace.outreach_command = lambda **kw: calls.append(kw) or {"status": "held", "sent": 0}
    workspace.chat("Send 20 emails with my resume", operation_id="daily-command-twenty")
    assert len(calls) == 1 and calls[0]["count"] == 20 and calls[0]["target"] == ""
    workspace.chat("Send 21 emails", operation_id="daily-command-overlimit")
    assert len(calls) == 1


def test_empty_send_refreshes_once_but_preview_never_verifies(tmp_path):
    path = tmp_path / "key.json"
    path.write_text(json.dumps({"key": "k" * 40}))
    calls = []

    def respond(request):
        calls.append(request.url.path)
        assert request.url.host == "127.0.0.1" and request.url.port == 8015
        if request.url.path.endswith("preview"):
            return httpx.Response(
                200,
                json={"status": "held", "candidates": [], "reason": "no_fresh_verified_contact"},
            )
        if request.url.path.endswith("prepare"):
            return httpx.Response(
                200,
                json={"candidates": [{"company": "example.invalid"}], "selection_hash": "a" * 64},
            )
        assert json.loads(request.content)["selection_hash"] == "a" * 64
        return httpx.Response(200, json={"status": "completed", "sent": 1})

    bridge = OutreachBridge(
        path, lambda **kw: httpx.Client(transport=httpx.MockTransport(respond), **kw)
    )
    assert (
        bridge(count=1, target="", operation_id="fictional-request", execute=False)["status"]
        == "held"
    )
    assert len(calls) == 1
    assert bridge(count=1, target="", operation_id="fictional-request", execute=True)["sent"] == 1
    assert [p.rsplit("-", 1)[-1] for p in calls] == ["preview", "preview", "prepare", "request"]


def test_prepare_is_durable_and_never_sends(workspace, db, monkeypatch):
    from app.campaigns import contact_verification

    host = host_for(db)
    host.config["incremental_contact_verification"] = True
    checks, enrolled = [], []
    host.enroll_contacts = lambda: enrolled.append(True)
    host.send_candidate = lambda _: pytest.fail("preparation must not send")
    monkeypatch.setattr(
        chat_outreach,
        "plan",
        lambda *a: {
            "status": "held",
            "candidates": [],
            "reason": "no_fresh_verified_contact",
            "remaining": 20,
        },
    )
    monkeypatch.setattr(
        contact_verification,
        "verify_window",
        lambda *a: (
            checks.append(True)
            or {"status": "complete", "checked": 2, "verified": 0, "requests": 6}
        ),
    )
    request = chat_outreach.Prepare(operation_id="prepare-only-fictional")
    result = chat_outreach.prepare(host, request)
    assert result["reason"] == "verification_no_eligible_contact"
    assert chat_outreach.prepare(host, request) == result
    assert len(checks) == len(enrolled) == 1
    with pytest.raises(ApplicationError, match="identity_conflict"):
        chat_outreach.prepare(host, request.model_copy(update={"count": 2}))


def test_preparation_and_hourly_verification_share_window_across_restart(
    workspace, db, monkeypatch
):
    from app.campaigns import contact_verification, store

    host = host_for(db)
    checks = []
    monkeypatch.setattr(store, "authority", lambda *a: None)
    monkeypatch.setattr(
        contact_verification,
        "verify_next",
        lambda *a, **kw: (
            checks.append(True)
            or {"status": "complete", "checked": 2, "verified": 0, "requests": 6}
        ),
    )
    now = datetime(2026, 12, 17, 2, 30, tzinfo=UTC)
    assert contact_verification.verify_window(host, now=now)["requests"] == 6
    assert (
        contact_verification.verify_window(host_for(db), now=now + timedelta(minutes=20))[
            "requests"
        ]
        == 0
    )
    assert len(checks) == 1

    def crash(*a, **kw):
        checks.append(True)
        raise SystemExit("fictional interruption")

    monkeypatch.setattr(contact_verification, "verify_next", crash)
    with pytest.raises(SystemExit):
        contact_verification.verify_window(host, now=now + timedelta(hours=1))
    assert (
        contact_verification.verify_window(host_for(db), now=now + timedelta(hours=1, minutes=10))[
            "requests"
        ]
        == 0
    )
    assert len(checks) == 2


def test_prepare_shares_existing_dispatch_lock(workspace, db, monkeypatch):
    host = host_for(db)
    monkeypatch.setattr(chat_outreach, "plan", lambda *a: pytest.fail("locked preparation"))
    from sqlalchemy import text

    with db.kw["bind"].connect() as c:
        c.execute(text("SELECT pg_advisory_lock(hashtextextended('autonomous-hourly-host',0))"))
        c.commit()
        try:
            assert (
                chat_outreach.prepare(
                    host, chat_outreach.Prepare(operation_id="prepare-locked-fictional")
                )["status"]
                == "busy"
            )
        finally:
            c.execute(
                text("SELECT pg_advisory_unlock(hashtextextended('autonomous-hourly-host',0))")
            )
            c.commit()
