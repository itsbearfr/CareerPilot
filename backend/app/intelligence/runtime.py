"""Durable model cache, spend reservations and task-specific validation. Default disabled."""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from threading import Lock
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, ValidationError
from sqlalchemy import func, or_, select, text

from app.applications.domain import digest
from app.intelligence.local import LocalStructuredProvider
from app.intelligence.tasks import (
    PROMPT_VERSION,
    SYSTEM,
    CareerConversation,
    Conversation,
    Extraction,
    TailoringPlan,
    WritingPlan,
    baseline_extract,
)
from app.matching.providers import ModelError, OpenAIProvider, StructuredProvider
from app.matching.schemas import StrictModel
from app.models import InferenceRecord


class ModelConfig(StrictModel):
    provider: Literal["disabled", "openai", "local", "groq"] = "disabled"
    model: str = Field(default="", max_length=160)
    local_model_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    local_gpu_layers: int | None = Field(default=None, ge=0, le=100)
    paid_authorized: bool = False
    private_remote_authorized: bool = False
    free_hosted_authorized: bool = False
    zero_retention_confirmed: bool = False
    typed_chat_authorized: bool = False
    requests_per_day: int = Field(default=60, ge=1, le=500)
    daily_budget_microusd: int = Field(default=0, ge=0, le=100_000_000)
    input_microusd_per_token: float = Field(default=0, ge=0, allow_inf_nan=False)
    output_microusd_per_token: float = Field(default=0, ge=0, allow_inf_nan=False)
    requests_per_minute: int = Field(default=5, ge=1, le=30)


def openai_provider(config, api_key, client):
    if config.provider != "openai" or not config.paid_authorized:
        raise ValueError("paid_inference_not_authorized")
    return OpenAIProvider(api_key, config.model, client, system_prompt=SYSTEM)


def usage_cost(config, prompt, completion):
    """Round up once per inference in the ledger's integral microdollar units."""
    amount = prompt * Decimal(str(config.input_microusd_per_token)) + completion * Decimal(
        str(config.output_microusd_per_token)
    )
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


class Intelligence:
    def __init__(self, sessions, config, provider: StructuredProvider | None = None):
        self.sessions, self.config, self.provider = sessions, config, provider
        self.provider_lock = Lock()

    def run(self, task, payload, *, private=False, retry_failed_local=False):
        if task not in {"extract", "write", "chat", "career_chat", "tailor"}:
            raise ValueError("unknown_intelligence_task")
        config = self.config
        if task == "career_chat" and not config.typed_chat_authorized:
            return self.fallback(task, payload, "typed_chat_not_authorized")
        if config.provider == "disabled" or self.provider is None:
            return self.fallback(task, payload, "provider_disabled")
        if config.provider == "groq":
            if (
                not config.free_hosted_authorized
                or not config.zero_retention_confirmed
                or config.paid_authorized
                or config.input_microusd_per_token
                or config.output_microusd_per_token
                or config.daily_budget_microusd
            ):
                return self.fallback(task, payload, "free_hosted_setup_required")
            if private and not config.private_remote_authorized:
                return self.fallback(task, payload, "private_content_stays_local")
        if config.provider == "openai" and (
            not config.paid_authorized or (private and not config.private_remote_authorized)
        ):
            return self.fallback(task, payload, "remote_inference_not_authorized")
        if config.provider == "openai" and (
            config.input_microusd_per_token <= 0 or config.output_microusd_per_token <= 0
        ):
            return self.fallback(task, payload, "reviewed_token_prices_required")
        schema_type = {
            "extract": Extraction,
            "write": WritingPlan,
            "chat": Conversation,
            "career_chat": CareerConversation,
            "tailor": TailoringPlan,
        }[task]
        # Overestimate tokens using UTF-8 bytes plus schema/system overhead. No raw inputs in audit.
        input_cap = (
            len(json.dumps(payload).encode())
            + len(json.dumps(schema_type.model_json_schema()).encode())
            + len(SYSTEM.encode())
            + 1000
        )
        if input_cap > 40000:
            return self.fallback(task, payload, "input_limit")
        output_cap = getattr(self.provider, "max_completion_tokens", 1500)
        if type(output_cap) is not int or not 1 <= output_cap <= 2**31 - 1:
            return self.fallback(task, payload, "invalid_output_limit")
        reserved = usage_cost(config, input_cap, output_cap) if config.provider == "openai" else 0
        identity = digest(
            {
                "task": task,
                "payload": payload,
                "model": config.model,
                "model_digest": config.local_model_digest,
                "local_protocol": "evidence-select-v2" if task == "tailor" else "schema-cited-v1",
                "provider": config.provider,
                "prompt": PROMPT_VERSION,
                "schema": schema_type.model_json_schema(),
                **(
                    {"hosted_protocol": getattr(self.provider, "protocol_version", "v1")}
                    if config.provider == "groq"
                    else {}
                ),
            }
        )
        now = datetime.now(UTC)
        with self.sessions.begin() as s:
            s.execute(text("SELECT pg_advisory_xact_lock(710051230)"))
            old = s.get(InferenceRecord, identity)
            # A new user chat request may retry a *finished* free local inference failure.
            # Keep every prior record. Never retry in-flight work, remote charges, or actions.
            if retry_failed_local and task == "chat" and config.provider == "local":
                for _ in range(2):
                    if not old or old.status != "uncertain" or old.latency_ms is None:
                        break
                    if old.provider != "local" or old.reserved_microusd != 0:
                        break
                    finished = old.created_at + timedelta(milliseconds=old.latency_ms)
                    if now < finished + timedelta(seconds=30):
                        return self.fallback(task, payload, "local_retry_cooldown")
                    identity = digest({"local_chat_retry_of": identity})
                    old = s.get(InferenceRecord, identity)
            if old:
                if old.status == "complete":
                    return {
                        "mode": config.provider,
                        "cached": True,
                        "output": old.output,
                        "record_id": identity,
                        "model": config.model,
                        "model_digest": config.local_model_digest,
                    }
                reason = (
                    (old.output or {}).get("failure_reason") if config.provider == "local" else None
                )
                return self.fallback(task, payload, reason or "prior_inference_unresolved_no_retry")
            rows = s.scalars(
                select(InferenceRecord).where(
                    or_(
                        InferenceRecord.actual_microusd.is_(None),
                        InferenceRecord.created_at
                        >= now.astimezone(ZoneInfo("Asia/Kolkata"))
                        .replace(hour=0, minute=0, second=0, microsecond=0)
                        .astimezone(UTC),
                    )
                )
            ).all()
            spent = sum(
                r.actual_microusd if r.actual_microusd is not None else r.reserved_microusd
                for r in rows
            )
            if spent + reserved > config.daily_budget_microusd:
                return self.fallback(task, payload, "model_budget_exhausted")
            recent = s.scalar(
                select(func.count())
                .select_from(InferenceRecord)
                .where(InferenceRecord.created_at >= now - timedelta(minutes=1))
            )
            if recent >= config.requests_per_minute:
                return self.fallback(task, payload, "model_rate_limit")
            day_start = (
                now.astimezone(ZoneInfo("Asia/Kolkata"))
                .replace(hour=0, minute=0, second=0, microsecond=0)
                .astimezone(UTC)
            )
            if (
                config.provider == "groq"
                and sum(r.provider == "groq" and r.created_at >= day_start for r in rows)
                >= config.requests_per_day
            ):
                return self.fallback(task, payload, "hosted_daily_limit")
            s.add(
                InferenceRecord(
                    id=identity,
                    provider=config.provider,
                    model=config.model,
                    prompt_version=PROMPT_VERSION,
                    task=task,
                    status="dispatching",
                    created_at=now,
                    input_tokens=input_cap,
                    output_tokens=output_cap,
                    reserved_microusd=reserved,
                )
            )
        started = time.monotonic()
        try:
            with self.provider_lock:
                value = schema_type.model_validate(
                    self.provider.assess(payload, schema_type.model_json_schema())
                )
                usage = getattr(self.provider, "last_usage", None)
            if task == "extract":
                value.grounded(payload["source"])
            elif task in {"chat", "career_chat"}:
                value.grounded(payload["sources"])
            elif task == "tailor":
                value.grounded(payload)
            else:
                if any(k not in payload["facts"] for k in value.fact_ids) or any(
                    k not in payload.get("company_facts", {}) for k in value.company_fact_ids
                ):
                    raise ValueError("unsupported_fact_ids")
                if value.template != payload["template"]:
                    raise ValueError("task_template_changed")
            with self.sessions.begin() as s:
                row = s.get(InferenceRecord, identity)
                row.status, row.output = "complete", value.model_dump(mode="json")
                row.latency_ms = round(1000 * (time.monotonic() - started))
                if isinstance(usage, dict) and all(
                    type(usage.get(k)) is int and usage[k] >= 0
                    for k in ["prompt_tokens", "completion_tokens"]
                ):
                    row.input_tokens, row.output_tokens = (
                        usage["prompt_tokens"],
                        usage["completion_tokens"],
                    )
                    row.actual_microusd = (
                        usage_cost(config, row.input_tokens, row.output_tokens)
                        if config.provider == "openai"
                        else 0
                    )
                elif config.provider in {"local", "groq"}:
                    row.actual_microusd = 0
            return {
                "mode": config.provider,
                "cached": False,
                "output": value.model_dump(),
                "record_id": identity,
                "model": config.model,
                "model_digest": config.local_model_digest,
            }
        except Exception as exc:
            safe_errors = {
                "local_model_memory_unavailable",
                "local_model_not_running",
                "local_model_timeout",
                "local_model_request_failed",
                "local_model_truncated",
                "local_model_tools_forbidden",
                "local_model_digest_changed_or_missing",
                "local_model_response_invalid",
                "unknown_conversation_source",
                "unsupported_numeric_claim",
                "ungrounded_tailoring_priority",
                "ungrounded_tailoring_gap",
                "unsupported_fact_ids",
                "task_template_changed",
                "hosted_key_invalid",
                "hosted_access_denied",
                "hosted_free_quota_reached",
                "hosted_request_failed",
                "hosted_response_too_large",
                "hosted_output_rejected",
                "hosted_timeout",
                "hosted_response_invalid",
            }
            reason = (
                str(exc)
                if isinstance(exc, (ModelError, ValueError)) and str(exc) in safe_errors
                else (
                    "model_output_schema_invalid"
                    if isinstance(exc, ValidationError)
                    else "inference_failed_or_ungrounded"
                )
            )
            with self.sessions.begin() as s:
                row = s.get(InferenceRecord, identity)
                row.status = "uncertain"
                row.latency_ms = round(1000 * (time.monotonic() - started))
                row.output = {"failure_reason": reason}
                if config.provider in {"local", "groq"}:
                    row.actual_microusd = 0
            return self.fallback(task, payload, reason)

    @staticmethod
    def fallback(task, payload, reason):
        output = baseline_extract(payload["source"]).model_dump() if task == "extract" else None
        return {
            "mode": "deterministic_fallback",
            "reason": reason,
            "output": output,
            "cached": False,
        }


def configured(sessions, preferences=None, config_path=None):
    """Operator-owned approval configuration; UI preferences cannot grant spend/data authority."""
    import httpx

    # Installed operator credentials/models must never turn regression fixtures into live calls.
    if sessions.kw["bind"].url.database == "careerpilot_test":
        return Intelligence(sessions, ModelConfig())
    path = (
        Path(config_path)
        if config_path
        else Path(__file__).resolve().parents[3] / "private/config/intelligence.json"
    )
    config = (
        ModelConfig.model_validate_json(path.read_text("utf-8")) if path.exists() else ModelConfig()
    )
    preference = preferences or {}
    if preference and (
        preference.get("provider") != config.provider or preference.get("model") != config.model
    ):
        return Intelligence(sessions, ModelConfig())
    if config.provider == "disabled" or not config.model:
        return Intelligence(sessions, ModelConfig())
    client = httpx.Client(trust_env=False, follow_redirects=False, timeout=30)
    if config.provider == "local":
        provider = LocalStructuredProvider(
            config.model, client, config.local_model_digest, config.local_gpu_layers
        )
    elif (
        config.provider == "groq"
        and config.free_hosted_authorized
        and config.zero_retention_confirmed
        and not config.paid_authorized
    ):
        from app.integrations.google_readonly import secure_vault
        from app.intelligence.hosted import GroqProvider

        key = secure_vault().get_password("CareerPilot.HostedModel.v1", "groq")
        if not key:
            client.close()
            return Intelligence(sessions, config)
        provider = GroqProvider(key, config.model, client)
    elif config.paid_authorized and os.environ.get("OPENAI_API_KEY"):
        provider = openai_provider(config, os.environ["OPENAI_API_KEY"], client)
    else:
        client.close()
        return Intelligence(sessions, ModelConfig())
    return Intelligence(sessions, config, provider)
