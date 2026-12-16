"""Local model boundary tests; synthetic transports, no model download or external calls."""

import json

import httpx
import pytest
from app.intelligence.local import LocalStructuredProvider
from app.intelligence.local_tailoring import prepare
from app.intelligence.tasks import Conversation, TailoringPlan
from app.matching.providers import ModelError


def test_local_provider_has_fixed_destination_no_thinking_or_tools():
    calls = []

    def respond(request):
        calls.append(request)
        body = json.loads(request.content)
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        assert body["think"] is False and body["stream"] is False
        assert body["options"]["num_ctx"] == 8192
        assert "tools" not in body and "Authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 25,
                "eval_count": 10,
                "message": {"content": '{"ok":true}'},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond), trust_env=False)
    p = LocalStructuredProvider("qwen3:4b", client)
    assert p.assess({"source": "fictional only"}, {"type": "object"}) == {"ok": True}
    assert p.last_usage == {"prompt_tokens": 25, "completion_tokens": 10} and len(calls) == 1


@pytest.mark.parametrize(
    "model", ["", "qwen3:cloud", "qwen3:4b-cloud", "https://example.com/model", "x@y"]
)
def test_cloud_or_url_models_rejected(model):
    with pytest.raises(ModelError, match="local_model_required"):
        LocalStructuredProvider(model, None)


@pytest.mark.parametrize(
    "reply",
    [
        {"done": True, "done_reason": "length", "message": {"content": "{}"}},
        {"done": True, "done_reason": "stop", "message": {"tool_calls": [{}]}},
        {"done": False},
    ],
)
def test_incomplete_or_tool_output_never_accepted(reply):
    p = LocalStructuredProvider(
        "qwen3:4b",
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply))),
    )
    with pytest.raises(ModelError):
        p.assess({}, {})


def test_redirect_never_transmits_private_payload_elsewhere():
    calls = []

    def respond(r):
        calls.append(str(r.url))
        return httpx.Response(307, headers={"Location": "https://example.com/collect"})

    p = LocalStructuredProvider(
        "qwen3:4b", httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True)
    )
    with pytest.raises(ModelError):
        p.assess({"private": "fictional"}, {})
    assert calls == [p.endpoint]


def test_tailoring_requires_real_section_and_exact_evidence():
    payload = {
        "sections": {"projects": "Built a Python tool."},
        "job_description": "Python required. Kubernetes preferred.",
    }
    raw = {
        "priorities": [
            {"section": "projects", "cv_quote": "Python", "jd_quote": "Python required"}
        ],
        "requirements_not_established": ["Kubernetes preferred"],
    }
    assert TailoringPlan.model_validate(raw).grounded(payload)
    raw["priorities"][0]["cv_quote"] = "Kubernetes expert"
    with pytest.raises(ValueError, match="ungrounded"):
        TailoringPlan.model_validate(raw).grounded(payload)


def test_changed_model_digest_refuses_before_private_prompt():
    calls = []

    def respond(r):
        calls.append((r.method, str(r.url)))
        return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "digest": "b" * 64}]})

    p = LocalStructuredProvider(
        "qwen3:4b", httpx.Client(transport=httpx.MockTransport(respond)), "a" * 64
    )
    with pytest.raises(ModelError, match="digest_changed"):
        p.assess({"private": "fictional"}, {})
    assert calls == [("GET", "http://127.0.0.1:11434/api/tags")]


def test_local_chat_exposes_schema_and_constrains_citations():
    original = Conversation.model_json_schema()

    def respond(request):
        body = json.loads(request.content)
        visible = json.loads(body["messages"][1]["content"])
        assert visible["response_schema"] == body["format"]
        assert body["format"]["$defs"]["CitedParagraph"]["properties"]["source_ids"]["items"][
            "enum"
        ] == ["verified-source"]
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 50,
                "eval_count": 20,
                "message": {"content": '{"paragraphs":[],"missing_evidence":[]}'},
            },
        )

    provider = LocalStructuredProvider(
        "qwen3:4b", httpx.Client(transport=httpx.MockTransport(respond))
    )
    provider.assess({"sources": [{"id": "verified-source", "text": "Fictional."}]}, original)
    assert "enum" not in original["$defs"]["CitedParagraph"]["properties"]["source_ids"]["items"]


def test_tailoring_ids_resolve_only_exact_source_text():
    payload = {
        "sections": {"projects": "Built a Python retrieval tool."},
        "job_description": "Python and retrieval experience preferred.",
    }
    request, _, decode = prepare(payload)
    cv_id = request["cv_sections"][0]["evidence"][0]["id"]
    jd_id = request["job_evidence"][0]["id"]
    chosen = {"cv_evidence_id": cv_id, "jd_evidence_id": jd_id}
    output = decode({"priorities": [chosen], "requirements_not_established_ids": []})
    assert TailoringPlan.model_validate(output).grounded(payload)
    with pytest.raises(KeyError):
        decode({"priorities": [{**chosen, "cv_evidence_id": "invented"}],
                "requirements_not_established_ids": []})
    repeated = decode({"priorities": [chosen, chosen], "requirements_not_established_ids": []})
    assert repeated == output
    with pytest.raises(KeyError):
        decode({"priorities": [chosen, {**chosen, "jd_evidence_id": "invented"}],
                "requirements_not_established_ids": []})
