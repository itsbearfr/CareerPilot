"""Bounded, non-streaming Ollama transport. Private prompts have one loopback destination."""

import json
from copy import deepcopy

import httpx

from app.intelligence.local_tailoring import prepare as prepare_tailoring
from app.intelligence.tasks import SYSTEM
from app.matching.providers import ModelError


class LocalStructuredProvider:
    endpoint = "http://127.0.0.1:11434/api/chat"

    def __init__(self, model, client, expected_digest=None, gpu_layers=None):
        if not model or model.endswith((":cloud", "-cloud")) or "/" in model or "@" in model:
            raise ModelError("local_model_required")
        self.model, self.client = model, client
        self.expected_digest = expected_digest
        if gpu_layers is not None and (type(gpu_layers) is not int or not 0 <= gpu_layers <= 100):
            raise ModelError("invalid_local_gpu_layers")
        self.gpu_layers = gpu_layers
        self.last_usage = None

    def assess(self, payload, schema):
        decode = lambda value: value  # noqa: E731
        tailoring = "sections" in payload and "job_description" in payload
        if tailoring:
            payload, schema, decode = prepare_tailoring(payload)
        schema = deepcopy(schema)
        citations = schema.get("$defs", {}).get("CitedParagraph", {})
        if citations and payload.get("sources"):
            citations["properties"]["source_ids"]["items"]["enum"] = [
                source["id"] for source in payload["sources"]
            ]
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "request": payload,
                            "response_schema": schema,
                            "output_instruction": (
                                "Return final JSON only. Rank sections using one evidence ID "
                                "per distinct CV section. Do not repeat a section or copy text."
                            )
                            if tailoring
                            else (
                                "Return final JSON only, matching this schema. Do not describe "
                                "your reasoning process. Be concise: for chat use at most three "
                                "short paragraphs. Cite the supplied source IDs exactly. "
                                "Do not number prose paragraphs or invent numerical summaries. "
                                "Only use numerical claims explicitly stated in cited text. "
                            ),
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            "format": schema,
            "stream": False,
            "think": False,
            "keep_alive": "5m",
            "options": {
                "temperature": 0.2,
                "seed": 0,
                "repeat_penalty": 1.05,
                "num_ctx": 8192,
                "num_predict": 1500,
            },
        }
        if self.gpu_layers is not None:
            body["options"]["num_gpu"] = self.gpu_layers
        self.last_usage = None
        try:
            if self.expected_digest:
                tags = self.client.get(
                    "http://127.0.0.1:11434/api/tags", timeout=3, follow_redirects=False
                )
                if tags.status_code != 200 or not any(
                    m.get("name") == self.model and m.get("digest") == self.expected_digest
                    for m in tags.json().get("models", [])
                ):
                    raise ModelError("local_model_digest_changed_or_missing")
            response = self.client.post(
                self.endpoint,
                json=body,
                timeout=httpx.Timeout(180, connect=3),
                follow_redirects=False,
            )
            if response.status_code != 200 or len(response.content) > 128 * 1024:
                if response.status_code != 200 and len(response.content) < 128 * 1024:
                    # Classify known runtime errors; never persist prompts or raw provider text.
                    try:
                        error = str(response.json().get("error", "")).casefold()
                    except (ValueError, AttributeError):
                        error = ""
                    if any(
                        s in error
                        for s in (
                            "out of memory",
                            "out-of-memory",
                            "insufficient memory",
                            "failed to allocate",
                            "new guard page for the stack cannot be created",
                        )
                    ):
                        raise ModelError("local_model_memory_unavailable")
                raise ModelError("local_model_request_failed")
            data = response.json()
            if data.get("done") is not True or data.get("done_reason") != "stop":
                raise ModelError("local_model_truncated")
            message = data["message"]
            if message.get("tool_calls"):
                raise ModelError("local_model_tools_forbidden")
            self.last_usage = {
                "prompt_tokens": data["prompt_eval_count"],
                "completion_tokens": data["eval_count"],
            }
            return decode(json.loads(message["content"]))
        except httpx.ConnectError:
            raise ModelError("local_model_not_running") from None
        except httpx.TimeoutException:
            raise ModelError("local_model_timeout") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise ModelError("local_model_response_invalid") from None
