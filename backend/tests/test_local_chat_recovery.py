"""Explicit new free-local chat attempts retain failed audit and never retry actions."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.assistant.model_status import failure_message
from app.intelligence.local import LocalStructuredProvider
from app.intelligence.runtime import Intelligence, ModelConfig
from app.matching.providers import ModelError
from app.models import InferenceRecord
from sqlalchemy import select
from test_application_postgres import db  # noqa: F401


class Local:
    calls = 0
    fail = True

    def assess(self, payload, schema):
        self.calls += 1
        if self.fail:
            raise ModelError("local_model_memory_unavailable")
        return {
            "paragraphs": [{"text": "Python experience.", "source_ids": ["s"]}],
            "missing_evidence": [],
        }


def age(sessions):
    with sessions.begin() as s:
        for row in s.scalars(select(InferenceRecord)):
            row.created_at = datetime.now(UTC) - timedelta(minutes=2)


def test_explicit_retry_recovers_completed_local_failure_without_erasing_audit(db):  # noqa: F811
    p = Local()
    service = Intelligence(db, ModelConfig(provider="local", model="fixture"), p)
    payload = {"sources": [{"id": "s", "text": "Python experience."}]}
    first = service.run("chat", payload, retry_failed_local=True)
    assert first["reason"] == "local_model_memory_unavailable"
    assert service.run("chat", payload, retry_failed_local=True)["reason"] == "local_retry_cooldown"
    age(db)
    p.fail = False
    result = service.run("chat", payload, retry_failed_local=True)
    assert result["output"] and p.calls == 2
    assert service.run("chat", payload, retry_failed_local=True)["cached"] and p.calls == 2
    with db() as s:
        rows = s.scalars(select(InferenceRecord)).all()
        assert sorted(r.status for r in rows) == ["complete", "uncertain"]
        assert all(r.actual_microusd == 0 for r in rows)


def test_retry_chain_is_bounded_and_inflight_never_retried(db):  # noqa: F811
    p = Local()
    service = Intelligence(db, ModelConfig(provider="local", model="fixture"), p)
    payload = {"sources": []}
    for _ in range(6):
        service.run("chat", payload, retry_failed_local=True)
        age(db)
    assert p.calls == 3
    with db.begin() as s:
        for row in s.scalars(select(InferenceRecord)):
            row.status, row.latency_ms = "dispatching", None
    service.run("chat", payload, retry_failed_local=True)
    assert p.calls == 3


@pytest.mark.parametrize(
    "error,code",
    [
        ("cudaMalloc failed: out of memory", "local_model_memory_unavailable"),
        ("failed to allocate CUDA_Host buffer", "local_model_memory_unavailable"),
        ("model loading failed for other reason", "local_model_request_failed"),
    ],
)
def test_runtime_errors_are_safe_and_specific(error, code):
    p = LocalStructuredProvider(
        "fixture",
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(500, json={"error": error}))
        ),
    )
    with pytest.raises(ModelError, match=code):
        p.assess({}, {})
    assert "not authorized" not in failure_message(code)


def test_gpu_override_is_bounded_without_remote_fallback():
    seen = []

    def reply(r):
        import json

        seen.append(json.loads(r.content))
        return httpx.Response(500, json={"error": "other failure"})

    p = LocalStructuredProvider(
        "fixture", httpx.Client(transport=httpx.MockTransport(reply)), gpu_layers=16
    )
    with pytest.raises(ModelError):
        p.assess({}, {})
    assert seen[0]["options"]["num_gpu"] == 16
    with pytest.raises(ModelError):
        LocalStructuredProvider("fixture", None, gpu_layers=-1)
