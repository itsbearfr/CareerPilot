"""Integrated product actions over existing planning, lifecycle and intelligence services."""

from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.applications import assisted
from app.applications.domain import digest
from app.dashboard import communication
from app.dashboard.product import mutate
from app.intelligence.runtime import configured
from app.intelligence.semantic import LocalEmbeddings, hybrid
from app.intelligence.tasks import WritingPlan, compose
from app.models import (
    Application,
    CampaignBudget,
    CommunicationNotification,
    InferenceRecord,
    QueueOutbox,
)
from app.opportunities.projections import project_catalog as jobs
from app.repositories.planning import state

ROOT = Path(__file__).resolve().parents[3]


def verified_sentences(profile):
    facts = {}
    candidate = profile.get("candidate", {})
    skills = candidate.get("skills", {})
    if skills.get("status") == "verified" and skills.get("value"):
        facts["skills"] = "My technical skills include " + ", ".join(skills["value"]) + "."
    for i, project in enumerate(candidate.get("projects", [])):
        if project.get("status") == "verified" and isinstance(project.get("value"), str):
            facts[f"project_{i}"] = project["value"]
    return facts


def install(app, sessions, profile):
    from app.dashboard.discovery import install as install_discovery

    install_discovery(app, sessions, profile)
    app.state.embedding_model = None
    app.state.intelligence = configured(sessions)

    class Action(BaseModel):
        model_config = ConfigDict(extra="forbid")
        action: str
        expected_version: int = Field(ge=1)
        payload: dict = Field(default_factory=dict)

    @app.get("/api/workflows")
    def overview():
        with sessions.begin() as s:
            row = state(s)
            calls = s.scalars(select(InferenceRecord)).all()
            grants = []
            for budget in s.scalars(select(CampaignBudget)):
                grant = next(
                    (v for v in reversed(budget.history) if v.get("kind") == "campaign_authority"),
                    None,
                )
                if grant:
                    grants.append(
                        {
                            "campaign_id": grant["manifest"]["campaign_id"],
                            "state": grant["state"],
                            "expires_at": grant["manifest"]["expires_at"],
                            "manifest_sha256": grant["manifest_sha256"],
                            "actions": grant["manifest"]["actions"],
                        }
                    )
            interventions = [
                {
                    "application_id": a.id,
                    "company": a.company,
                    "title": a.title,
                    "reason": a.next_action,
                    "blockers": a.blockers,
                }
                for a in s.scalars(
                    select(Application).where(
                        Application.next_action.in_(
                            ["campaign_intervention", "manual_reconciliation"]
                        )
                    )
                )
            ]
            live_campaign = False
            if app.state.production_review and app.state.campaign_runtime:
                stopped = s.scalar(
                    text(
                        "SELECT stopped FROM application_execution.control WHERE id='applications'"
                    )
                )
                live_campaign = not stopped and any(
                    g["state"] == "active"
                    and datetime.fromisoformat(g["expires_at"]) > datetime.now(UTC)
                    for g in grants
                )
            return {
                "version": row.version,
                "autonomy": {
                    "operational_status": app.state.campaign_status()
                    if hasattr(app.state, "campaign_status")
                    else None,
                    "operational_reports": row.data.get("operational_reports", []),
                    "runtime": row.data.get("campaign_runtime", {}),
                    "grants": grants,
                    "interventions": interventions,
                    "reports": row.data.get("campaign_reports", []),
                    "live_execution_enabled": live_campaign,
                    "runtime_installed": app.state.campaign_runtime,
                    "activation": "campaign_active"
                    if live_campaign
                    else "consolidated_campaign_approval_pending_or_stopped",
                },
                "assisted": assisted.records(s),
                "writing": row.data.get("writing", []),
                "responses": communication.records(s),
                "important_notifications": [
                    n.payload
                    for n in s.scalars(select(CommunicationNotification))
                    if n.payload.get("destination") == "private_dashboard"
                    and n.payload.get("category") in {"interview", "assessment"}
                ],
                "contact_verification": {
                    "checked": len(row.data.get("contact_verification", {})),
                    "verified": sum(
                        v.get("status") == "verified"
                        for v in row.data.get("contact_verification", {}).values()
                    ),
                    "held": sum(
                        v.get("status") == "held"
                        for v in row.data.get("contact_verification", {}).values()
                    ),
                },
                "extractions": row.data.get("extractions", {}),
                "discovery": row.data.get("discovery_report"),
                "public_discovery_enabled": app.state.public_discovery_enabled,
                "deadlines": row.data.get("deadlines", []),
                "campaign": row.data.get(
                    "campaign_config",
                    {"daily_time": "07:00", "timezone": "Asia/Kolkata", "recurring_enabled": False},
                ),
                "semantic": row.data.get("semantic", {}),
                "models": {
                    "settings": row.data.get("model_preferences", {}),
                    "embedding_available": (ROOT / "private/models/minilm/manifest.json").exists(),
                    "embedding_mode": "local_cpu",
                    "llm_enabled": app.state.intelligence.provider is not None,
                    "reason": "Remote inference needs separate spending and data-sharing approval",
                    "calls": len(calls),
                    "input_tokens": sum(r.input_tokens for r in calls),
                    "output_tokens": sum(r.output_tokens for r in calls),
                    "cost_microusd": sum(r.actual_microusd or 0 for r in calls),
                    "unresolved_reserved_microusd": sum(
                        r.reserved_microusd for r in calls if r.actual_microusd is None
                    ),
                },
                "capabilities": {
                    "preparation": "local_verified",
                    "semantic": "local_model",
                    "assisted_records": "local_private",
                    "browser_execution": "synthetic_verified_live_disabled",
                    "outreach": "local_drafts_sending_stopped",
                    "mailbox": "approved_snapshot_only",
                    "schedules": "configuration_only",
                },
            }

    @app.get("/api/workflows/resume/{job_key}")
    def resume_download(job_key: str):
        import hashlib
        import json

        with sessions.begin() as s:
            package = next((v for v in state(s).data["packages"] if v["job_key"] == job_key), None)
        metadata = package.get("resume") if package else None
        # Exactly the already approved AI asset. Never accept caller-supplied paths or URLs.
        registry = ROOT / "private/phase4_5/gmail_resume_access.json"
        if not registry.exists():
            raise HTTPException(409, "approved_asset_registry_required")
        filename = json.loads(registry.read_text("utf-8"))["requested_filename"]
        folder = ROOT / "private/phase4_5/assets"
        path = (folder / filename).resolve()
        if path.parent != folder.resolve() or "\r" in filename or "\n" in filename:
            raise HTTPException(409, "approved_asset_path_invalid")
        verification = ROOT / "private/phase4_5/gmail_resume_verification.json"
        if (
            not metadata
            or metadata.get("family") != "ai"
            or not path.exists()
            or not verification.exists()
        ):
            raise HTTPException(409, "verified_matching_resume_unavailable")
        expected = json.loads(verification.read_text("utf-8"))["sha256"]
        content = path.read_bytes()
        if metadata.get("sha256") != expected or hashlib.sha256(content).hexdigest() != expected:
            raise HTTPException(409, "approved_asset_integrity_changed")
        return Response(
            content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="AI-Engineering-Resume.pdf"',
                "Cache-Control": "no-store",
            },
        )

    @app.post("/api/workflows")
    def action(body: Action):
        p = body.payload
        try:
            with sessions.begin() as s:
                row = state(s)
                if row.version != body.expected_version:
                    raise ValueError("stale_version_reload")
                data = deepcopy(row.data)
                if body.action == "assisted_prepare":
                    package = next(
                        (v for v in data["packages"] if v["job_key"] == p.get("job_key")), None
                    )
                    if not package:
                        raise ValueError("prepare_application_first")
                    assisted.prepare(s, package, "assisted-prepare:" + package["package_hash"])
                elif body.action == "accept_review":
                    assisted.accept_review(
                        s,
                        p["application_id"],
                        int(p["application_version"]),
                        "review:" + str(uuid4()),
                    )
                elif body.action == "report_result":
                    assisted.record(
                        s,
                        p["application_id"],
                        int(p["application_version"]),
                        p.get("event_id") or str(uuid4()),
                        p["outcome"],
                        p.get("reference", ""),
                        p.get("note", ""),
                        receipt_confirmed=p.get("receipt_confirmed") is True,
                        happened_at=datetime.fromisoformat(p["happened_at"])
                        if p.get("happened_at")
                        else None,
                    )
                elif body.action == "confirm_answer":
                    package = next(v for v in data["packages"] if v["job_key"] == p["job_key"])
                    answer = next(a for a in package["answers"] if a["key"] == p["answer_key"])
                    if not isinstance(p.get("text"), str) or not 0 < len(p["text"]) <= 2000:
                        raise ValueError("bounded_answer_required")
                    data.setdefault("package_history", []).append(deepcopy(package))
                    answer.update(
                        text=p["text"],
                        requires_confirmation=False,
                        source="explicit_user_confirmation",
                    )
                    package["blockers"] = [
                        b for b in package["blockers"] if b != "answer:" + answer["key"]
                    ]
                    package["version"] += 1
                    package["package_hash"] = digest(
                        {k: v for k, v in package.items() if k != "package_hash"}
                    )
                elif body.action == "review_response":
                    communication.review(s, p)
                elif body.action == "writing":
                    job = next(j for j in jobs(app.state.catalog) if j["key"] == p["job_key"])
                    facts = verified_sentences(profile)
                    if not facts:
                        raise ValueError("verified_candidate_facts_required")
                    template = p.get("template", "motivation")
                    plan = WritingPlan(
                        fact_ids=list(facts)[:3], company_fact_ids=[], template=template
                    )
                    inference = app.state.intelligence.run(
                        "write",
                        {
                            "task": "writing_plan",
                            "template": template,
                            "facts": facts,
                            "company_facts": {},
                            "title": job["title"],
                        },
                        private=True,
                    )
                    if inference["output"]:
                        plan = WritingPlan.model_validate(inference["output"])
                    result = compose(plan, facts, {}, job["title"])
                    result.update(
                        id=str(uuid4()),
                        company=job["company"],
                        title=job["title"],
                        mode=inference["mode"],
                        template=template,
                        at=datetime.now(UTC).isoformat(),
                        recipient=None,
                        recipient_status="official_contact_verification_required",
                    )
                    data.setdefault("writing", []).append(result)
                elif body.action == "extract":
                    job = next(j for j in jobs(app.state.catalog) if j["key"] == p["job_key"])
                    if not job.get("description"):
                        raise ValueError("job_description_missing")
                    result = app.state.intelligence.run("extract", {"source": job["description"]})
                    data.setdefault("extractions", {})[job["key"]] = result
                elif body.action == "deadline":
                    value = datetime.fromisoformat(p["at"])
                    if value.tzinfo is None or p.get("kind") not in {
                        "assessment",
                        "interview",
                        "deadline",
                    }:
                        raise ValueError("timezone_and_event_kind_required")
                    if not 0 < len(p.get("title", "")) < 200:
                        raise ValueError("event_title_required")
                    event = {
                        "id": digest(p),
                        "at": value.astimezone(UTC).isoformat(),
                        "kind": p["kind"],
                        "title": p["title"],
                        "source": "user_recorded",
                        "historical": value < datetime.now(UTC),
                        "live_notification": False,
                    }
                    data.setdefault("deadlines", [])
                    if not any(e["id"] == event["id"] for e in data["deadlines"]):
                        data["deadlines"].append(event)
                elif body.action == "campaign_config":
                    import re

                    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", p.get("daily_time", "")):
                        raise ValueError("valid_daily_time_required")
                    data["campaign_config"] = {
                        "daily_time": p["daily_time"],
                        "timezone": "Asia/Kolkata",
                        "recurring_enabled": False,
                    }
                elif body.action == "model_preferences":
                    if set(p) - {"provider", "model", "semantic_weight"} or p.get(
                        "provider"
                    ) not in {"disabled", "openai", "local"}:
                        raise ValueError("model_preferences_only_no_authority")
                    weight = float(p.get("semantic_weight", 0))
                    if not 0 <= weight <= 0.4 or len(p.get("model", "")) > 160:
                        raise ValueError("invalid_model_settings")
                    data["model_preferences"] = {**p, "semantic_weight": weight, "enabled": False}
                    old = app.state.intelligence
                    app.state.intelligence = configured(sessions, p)
                    if old.provider and hasattr(old.provider, "client"):
                        old.provider.client.close()
                elif body.action == "semantic_rank":
                    facts = verified_sentences(profile)
                    if not facts:
                        raise ValueError("verified_profile_required")
                    if app.state.embedding_model is None:
                        app.state.embedding_model = LocalEmbeddings()
                    candidates = [j for j in jobs(app.state.catalog) if j["relevant"]][:199]
                    descriptions = [
                        (j["title"] + "\n" + (j.get("description") or ""))[:20000]
                        for j in candidates
                    ]
                    similarities = app.state.embedding_model.compare(
                        " ".join(facts.values()), descriptions
                    )
                    ranks = {}
                    for job, score in zip(candidates, similarities, strict=True):
                        decision = next(
                            (
                                m["application_policy"]
                                for m in job.get("matching", [])
                                if m["track"] == p.get("track", "summer_2027")
                            ),
                            None,
                        )
                        if decision:
                            ranks[job["key"]] = hybrid(
                                decision["score"],
                                score,
                                decision["eligibility"],
                                data.get("model_preferences", {}).get("semantic_weight", 0),
                            )
                            ranks[job["key"]]["description_coverage"] = bool(job.get("description"))
                    data["semantic"] = {
                        "model_revision": app.state.embedding_model.revision,
                        "rankings": ranks,
                        "at": datetime.now(UTC).isoformat(),
                        "mode": "actual_local_embedding_inference",
                        "cost_usd": 0,
                    }
                else:
                    raise ValueError("unsupported_workflow_action")
                data["events"].append(
                    {
                        "action": body.action,
                        "at": datetime.now(UTC).isoformat(),
                        "external_action": False,
                    }
                )
                row.data, row.version = data, row.version + 1
                return {"ok": True, "version": row.version, "external_action": False}
        except (ValueError, KeyError, StopIteration) as exc:
            raise HTTPException(
                409, str(exc) if isinstance(exc, ValueError) else "review_required"
            ) from None

    @app.post("/api/workflows/publish-local-audit")
    def publish():
        with sessions.begin() as s:
            rows = s.scalars(
                select(QueueOutbox)
                .where(QueueOutbox.delivered.is_(False))
                .where(QueueOutbox.payload["destination"].as_string() == "product_audit")
                .limit(100)
                .with_for_update(skip_locked=True)
            ).all()
            count = 0
            for row in rows:
                if row.payload.get("destination") == "product_audit":
                    row.delivered = True
                    row.attempts += 1
                    count += 1
            return {"published_local": count, "external_requests": 0}

    @app.post("/api/workflows/campaign-run")
    def campaign_run(body: Action):
        """One attended read/prepare/report cycle; no execution transport or live schedule."""
        with sessions.begin() as s:
            row = state(s)
            if row.version != body.expected_version or row.data["planning_stopped"]:
                raise HTTPException(409, "planning_stopped_or_stale_version")
        discovery = {"source": "retained_catalog", "requests": 0}
        if body.payload.get("refresh_sources") is True:
            discovery = app.state.discovery_refresh()
        with sessions.begin() as s:
            row = state(s)
            if row.data["planning_stopped"]:
                raise HTTPException(409, "planning_stopped_after_discovery")
            result = mutate(
                s,
                "plan_cycle",
                row.version,
                {"track": body.payload.get("track", "summer_2027")},
                app.state.catalog,
                app.state.reviews,
                profile,
            )
        semantic = "not_installed"
        if (ROOT / "private/models/minilm/manifest.json").exists():
            try:
                action(
                    Action(
                        action="semantic_rank",
                        expected_version=result["version"],
                        payload={"track": body.payload.get("track", "summer_2027")},
                    )
                )
                semantic = "actual_local_embeddings_advisory"
            except (ValueError, HTTPException):
                semantic = "unavailable_deterministic_ranking_preserved"
        return {
            "discovery": discovery,
            "preparation": result["last_run"],
            "semantic": semantic,
            "execution": "disabled_pending_exact_authorization",
            "monitoring": "local_records_and_user_supplied_messages",
            "submitted": 0,
            "emails_sent": 0,
            "recurring_enabled": False,
        }
